"""FastAPI entrypoint for the BuenChollo backend."""

import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import HTTPException, RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse

from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

from app.core.bootstrap import register_subscribers
from app.core.config import get_settings
from app.core.database import AsyncSessionLocal
from app.core.exceptions import DomainError
from app.core.health import router as health_router
from app.core.logging import configure_logging
from app.core.rate_limit import limiter, rate_limit_exceeded_handler
from app.core.body_limit import BodyLimitMiddleware
from app.core.cache_headers import CacheHeadersMiddleware
from app.core.request_id import REQUEST_ID_HEADER, RequestIdMiddleware, get_request_id
from app.core.security_headers import SecurityHeadersMiddleware
from app.core.sentry import init_sentry
from app.modules.products.api.router import router as products_router
from app.modules.catalog.api.router import router as catalog_router
from app.modules.categories.api.router import router as categories_router
from app.modules.deals.api.router import router as deals_router
from app.modules.stores.api.router import router as stores_router
from app.modules.users.api.router import router as auth_router
from app.modules.telegram.api.router import router as telegram_router
from app.modules.alerts.api.router import router as alerts_router
from app.modules.notifications.api.router import router as notifications_router
from app.modules.comments.api.router import router as comments_router
from app.modules.deal_autopilot.api.router import router as deal_autopilot_router
from app.modules.deal_autopilot.application.heartbeat import start_autopilot_heartbeat
from app.modules.scheduled_deals.api.router import router as scheduled_deals_router
from app.modules.scheduled_deals.application.overdue_watchdog import start_overdue_watchdog
from app.modules.scheduled_tasks.api.router import router as scheduled_tasks_router
from app.modules.blog.api.router import router as blog_router
from app.modules.blog_comments.api.router import router as blog_comments_router
from app.modules.analytics.api.router import router as analytics_router
from app.modules.emails.api.router import router as emails_router
from app.modules.submissions.api.router import router as submissions_router
from app.modules.submissions.api.admin_router import router as admin_submissions_router
from app.modules.affiliates.api.router import router as affiliates_router
from app.modules.facebook.api.router import router as facebook_router
from app.modules.instagram.api.router import router as instagram_router
from app.modules.whatsapp.api.router import router as whatsapp_router
from app.modules.store_search.api.router import router as store_search_router

settings = get_settings()
# Conecta los suscriptores del bus de eventos (Instagram, avisos al admin…).
register_subscribers()
configure_logging(settings.log_level, fmt=settings.log_format)
# Sentry debe inicializarse cuanto antes para capturar errores de arranque.
# Si SENTRY_DSN está vacío, no se inicializa y la app funciona normal.
init_sentry(settings)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Ciclo de vida: inicia y detiene el scheduler (si va en este proceso) y el
    vigilante de programaciones atrasadas."""
    scheduler = None
    if not settings.scheduler_enabled:
        # Scheduler en proceso dedicado (app.run_scheduler) — necesario con
        # uvicorn --workers N para no ejecutar los jobs N veces (M-07).
        logger.info("Scheduler desactivado en este proceso (SCHEDULER_ENABLED=false).")
    else:
        try:
            from app.scheduler import build_deals_scheduler

            scheduler, _cleaner = build_deals_scheduler(settings)
            scheduler.start()
            logger.info(
                "Background scheduler iniciado: "
                "mark_expired + verify/publish scheduled (cada 5 min) | price_check (diario)"
            )
        except Exception as exc:
            logger.warning("Scheduler no disponible, la API arranca sin él: %s", exc)

    # Aviso de programaciones atrasadas: aquí y no en el scheduler, que es lo
    # que vigila (incidente del 2026-12-10).
    watchdogs = [
        task for task in (
            start_overdue_watchdog(settings, AsyncSessionLocal),
            start_autopilot_heartbeat(settings, AsyncSessionLocal),
        ) if task is not None
    ]

    yield  # La aplicación está en funcionamiento

    for watchdog in watchdogs:
        watchdog.cancel()
        with suppress(asyncio.CancelledError):
            await watchdog

    if scheduler and scheduler.running:
        scheduler.shutdown(wait=False)
        logger.info("Background scheduler detenido.")


# Documentación interactiva (/docs, /redoc, /openapi.json) solo fuera de producción.
_docs_enabled = settings.app_env != "production"
app = FastAPI(
    title=settings.app_name,
    lifespan=lifespan,
    docs_url="/docs" if _docs_enabled else None,
    redoc_url="/redoc" if _docs_enabled else None,
    openapi_url="/openapi.json" if _docs_enabled else None,
)

# Registro del limiter en el state de la app — slowapi lo resuelve por aquí.
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, rate_limit_exceeded_handler)

# ── Middlewares ──────────────────────────────────────────────────────────────
# Orden de registro = orden inverso de ejecución en Starlette. Queremos:
#   1) RequestId  (etiqueta toda la cadena)
#   2) RateLimit  (filtra antes de tocar la lógica)
#   3) CORS       (envuelve la respuesta final)
# Así que registramos en orden inverso: CORS, RateLimit, RequestId.
cors_origins = settings.effective_cors_origins
logger.info("CORS origins configurados: %s", cors_origins)
_allow_all = "*" in cors_origins
# En producción `Settings` ya rechaza CORS_ORIGINS con '*' (arranque fallido).
if settings.app_env == "production" and not settings.analytics_hash_secret:
    logger.warning(
        "SECURITY: ANALYTICS_HASH_SECRET no está definido en producción; la analítica "
        "usa SUPABASE_KEY como secreto HMAC de respaldo. Define ANALYTICS_HASH_SECRET "
        "(secreto aleatorio propio) para desacoplarlo."
    )
# Límite de cuerpo (1 MB; más en la subida de imágenes): se registra ANTES que CORS (queda
# dentro de él) para que el 413 lleve cabeceras CORS, pero sigue cortando antes
# del routing y de que se interprete el cuerpo.
app.add_middleware(BodyLimitMiddleware, limits={"/v1/submissions/images": 5_767_168})
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if _allow_all else cors_origins,
    allow_credentials=not _allow_all,  # credentials=True es incompatible con allow_origins=["*"]
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=[REQUEST_ID_HEADER],  # para que el browser pueda leerlo
)
app.add_middleware(SlowAPIMiddleware)
# Security headers: se registra DESPUÉS de CORS para que CORS pueda
# sobrescribir el Access-Control-* sin colisionar con la CSP. HSTS sólo
# en producción para no quemar el hostname en dev local con http://.
app.add_middleware(
    SecurityHeadersMiddleware,
    enable_hsts=settings.app_env == "production",
)
# Cache-Control explícito en /v1: no-store por defecto, s-maxage=30 sólo en
# listados públicos. Sin esto, Cloudflare/navegador deciden solos qué cachear
# (causa de los contadores obsoletos con F5 — Cloudflare.md § T9).
app.add_middleware(CacheHeadersMiddleware)
app.add_middleware(GZipMiddleware, minimum_size=500)
app.add_middleware(RequestIdMiddleware)


def _with_request_id_header(headers: dict[str, str] | None = None) -> dict[str, str]:
    """Devuelve los `headers` con `X-Request-Id` añadido si hay request en curso.

    Las respuestas que se construyen aquí (handlers de error) no pasan por
    `RequestIdMiddleware.dispatch` después, así que añadimos el header a mano
    para que el cliente lo siga viendo en respuestas 4xx/5xx.
    """
    result = dict(headers or {})
    rid = get_request_id()
    if rid:
        result[REQUEST_ID_HEADER] = rid
    return result


@app.exception_handler(DomainError)
async def domain_exception_handler(request: Request, exc: DomainError):
    """Traduce excepciones de dominio a HTTP usando `exc.http_status`.

    Mantiene el mensaje del dominio como `detail`. Los logs se quedan en
    INFO (no es un error inesperado, es lógica de negocio). Si crece a
    volumen, considerar nivel WARNING para 4xx y ERROR para 5xx.
    """
    logger.info("DomainError %s: %s", type(exc).__name__, exc)
    content: dict = {"detail": str(exc)}
    # Las excepciones de dominio pueden adjuntar un `payload` con datos
    # estructurados para el cliente (p. ej. el deal existente en un
    # conflicto de duplicado). Se fusiona en el body de la respuesta.
    if extra := getattr(exc, "payload", None):
        content |= extra
    return JSONResponse(
        status_code=exc.http_status,
        content=content,
        headers=_with_request_id_header(),
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    """422 con el formato de FastAPI, pero sin `input` ni `ctx`: FastAPI repite la
    entrada una vez por cada error y la respuesta multiplicaba lo recibido."""
    detail = [{"type": e["type"], "loc": e["loc"], "msg": e["msg"]} for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": detail}, headers=_with_request_id_header())


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    """Captura cualquier excepción no manejada y devuelve 500 genérico.

    Las HTTPException de FastAPI se manejan por su propia ruta; las
    DomainError tienen handler dedicado arriba.
    """
    if isinstance(exc, HTTPException):
        raise exc  # dejar que FastAPI lo maneje normalmente
    logger.exception("Error no manejado: %s", exc)
    # CORS para respuestas de error: SOLO reflejamos el `Origin` si está
    # explícitamente en la allowlist. NUNCA reflejar arbitrario + Allow-
    # Credentials:true (origin reflection, OWASP A05). Si la app está en
    # modo abierto (CORS_ORIGINS=*), repetimos "*" sin credenciales.
    # Ver docs/project/07-security.md SEC-02.
    origin = request.headers.get("origin", "")
    cors_headers: dict[str, str] = {}
    if _allow_all:
        cors_headers["Access-Control-Allow-Origin"] = "*"
    elif origin in cors_origins:
        cors_headers["Access-Control-Allow-Origin"] = origin
        cors_headers["Access-Control-Allow-Credentials"] = "true"
    return JSONResponse(
        status_code=500,
        content={"detail": "Error interno del servidor"},
        headers=_with_request_id_header(cors_headers),
    )


# ── Routers ───────────────────────────────────────────────────────────────────
# Todos los routers de negocio cuelgan de /v1/. Esto permite introducir /v2/
# en el futuro sin romper clientes existentes (cohabitación durante la
# migración). Sólo el health check queda sin versionar — es infraestructura,
# no contrato.
v1 = APIRouter(prefix="/v1")
v1.include_router(auth_router)
v1.include_router(products_router)
v1.include_router(catalog_router)
v1.include_router(categories_router)
v1.include_router(deals_router)
v1.include_router(stores_router)
v1.include_router(telegram_router)
v1.include_router(alerts_router)
v1.include_router(notifications_router)
v1.include_router(comments_router)
v1.include_router(scheduled_deals_router)
v1.include_router(deal_autopilot_router)
v1.include_router(scheduled_tasks_router)
v1.include_router(blog_router)
v1.include_router(blog_comments_router)
v1.include_router(analytics_router)
v1.include_router(emails_router)
v1.include_router(submissions_router)
v1.include_router(admin_submissions_router)
v1.include_router(affiliates_router)
v1.include_router(instagram_router)
v1.include_router(facebook_router)
v1.include_router(whatsapp_router)
v1.include_router(store_search_router)

app.include_router(v1)
app.include_router(health_router)  # /health y /health/ready — sin /v1


@app.get("/robots.txt", include_in_schema=False)
async def robots_txt() -> PlainTextResponse:
    """La API no es contenido indexable: bloquea todo rastreo de buscadores.

    Sin esto, Google rastrea api.buenchollotech.com (la propiedad de Search
    Console es de dominio completo) y reporta la raíz como error 404.
    """
    return PlainTextResponse("User-agent: *\nDisallow: /\n")
