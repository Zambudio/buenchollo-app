"""Application settings loaded from environment variables."""

import json
from functools import lru_cache
from typing import Annotated

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration for the API and external integrations."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        # Sin esto, un error al arrancar imprime parte de los valores del .env.
        hide_input_in_errors=True,
    )

    app_name: str = "BuenChollo API"
    app_env: str = "local"
    log_level: str = "INFO"
    # "json" (structured, una línea por log — recomendado para producción/Docker)
    # o "text" (formato legible — recomendado para desarrollo local).
    log_format: str = "json"

    # Rate limiting (slowapi). Desactivable con RATE_LIMIT_ENABLED=false
    # cuando se quieran bombardear endpoints en tests sin disparar 429.
    rate_limit_enabled: bool = True

    # Scheduler de mantenimiento de deals dentro del proceso web. Poner a
    # false cuando el scheduler corra en un proceso dedicado
    # (`python -m app.run_scheduler`) — imprescindible antes de subir
    # uvicorn a --workers N, o los jobs se ejecutarían N veces (M-07).
    scheduler_enabled: bool = True

    # Sentry (error tracking). Si SENTRY_DSN está vacío, el SDK no se
    # inicializa y todo funciona normal: útil en local y en tests.
    sentry_dsn: str = ""
    # Etiqueta del entorno enviada con cada evento. Si no se define
    # explícitamente, hereda app_env (local/staging/production).
    sentry_environment: str = ""
    # Sample rate de "transactions" (performance monitoring). 0.0 = sólo
    # errores, sin traces. Subir si se quiere medir latencias. Cobra
    # cuota en el plan free de Sentry, así que dejamos 0 por defecto.
    sentry_traces_sample_rate: float = 0.0
    # Versión de la app para tagging — útil para correlacionar bugs con
    # despliegues concretos. Vacío => no se manda.
    sentry_release: str = ""

    # Analítica first-party. El secreto HMAC pseudonimiza los identificadores
    # aleatorios del navegador antes de escribirlos en PostgreSQL.
    analytics_hash_secret: str = ""
    analytics_retention_months: int = Field(default=25, ge=1, le=25)

    # Orígenes CORS permitidos, separados por comas en la variable de entorno.
    # Ejemplo: CORS_ORIGINS=https://buenchollotech.com,https://www.buenchollotech.com
    # En local se puede dejar vacío o usar "*" para permitir cualquier origen.
    cors_origins: Annotated[list[str], NoDecode] = Field(default=["*"])

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, v: str | list) -> list[str]:
        # Acepta ambos formatos en la variable de entorno: JSON array
        # ('["a.com","b.com"]', formato histórico de los .env desplegados)
        # y CSV plano ('a.com,b.com'). Sin esto, un .env en formato JSON
        # se parsearía como CSV crudo dejando corchetes/comillas en los
        # orígenes ('["a.com"'), que nunca casarían con un Origin real.
        if isinstance(v, str):
            s = v.strip()
            if s.startswith("["):
                try:
                    parsed = json.loads(s)
                    if isinstance(parsed, list):
                        return [str(o).strip() for o in parsed if str(o).strip()]
                except json.JSONDecodeError:
                    pass  # no era JSON válido: se intenta como CSV
            return [origin.strip() for origin in s.split(",") if origin.strip()]
        return v

    @property
    def effective_cors_origins(self) -> list[str]:
        origins = list(dict.fromkeys(self.cors_origins))
        if self.app_env == "production" and "*" not in origins:
            origins.extend(
                origin
                for origin in (
                    "https://buenchollotech.com",
                    "https://www.buenchollotech.com",
                )
                if origin not in origins
            )
        if self.app_env != "production" and "*" not in origins:
            origins.extend(
                origin
                for origin in (
                    "http://localhost:8080",
                    "http://127.0.0.1:8080",
                    "http://localhost:8081",
                    "http://127.0.0.1:8081",
                    "http://localhost:8082",
                    "http://127.0.0.1:8082",
                    "http://localhost:5173",
                    "http://127.0.0.1:5173",
                )
                if origin not in origins
            )
        return origins

    amazon_client_id: str = ""
    amazon_client_secret: str = ""
    amazon_affiliate_tag: str = "buenchollo0b-21"
    amazon_api_version: str = "3.2"
    amazon_credential_version: str = ""
    # Turno común de llamadas a Amazon entre procesos (ADR-032).
    amazon_pace_enabled: bool = True

    # ── Redes de afiliación (Awin / Tradedoubler) ──────────────────────────────
    # Solo se usan en el servidor; nunca se devuelven al navegador ni se loguean.
    # AWIN_ACCESS_TOKEN: token OAuth2 de la Publisher API (Link Builder y programmes).
    # AWIN_FEED_API_KEY: clave de feeds de producto (distinta del token anterior).
    awin_publisher_id: str = ""
    awin_access_token: str = ""
    awin_feed_api_key: str = ""
    awin_rate_limit_per_minute: int = 20
    # Límites de la sincronización de feeds (descarga comprimida / descomprimida / filas).
    awin_feed_max_download_mb: int = 200
    awin_feed_max_uncompressed_mb: int = 1500
    awin_feed_max_rows: int = 300_000
    # TRADEDOUBLER_SITE_ID: ID del espacio promocional (sitio), no el de cuenta ni de programa.
    tradedoubler_site_id: str = ""
    tradedoubler_products_token: str = ""

    openai_api_key: str = ""
    openai_model: str = "gpt-6-luna"

    # ── Motor unificado de IA (OmniRoute / OpenCode / Modelos Gratuitos / Fallback) ──
    # Proveedor de IA: "omniroute", "opencode", "groq", "openrouter", "ollama", "openai", "custom"
    ai_provider: str = "omniroute"
    # URL base del endpoint OpenAI-compatible (OmniRoute local por defecto: http://127.0.0.1:20128/v1)
    ai_base_url: str = "http://127.0.0.1:20128/v1"
    # Clave de API para el router o proveedor (en local/OmniRoute puede ser cualquier string no vacío si no hay auth)
    ai_api_key: str = ""
    # Modelo principal
    ai_model: str = "omniroute/oc/deepseek-v4-flash-free"
    # Modelos de fallback en cascada en caso de rate-limit (429) o indisponibilidad
    ai_fallback_models: Annotated[list[str], NoDecode] = Field(
        default=["llama-3.3-70b-versatile", "gemini-2.0-flash", "deepseek-chat"]
    )
    ai_temperature: float = 0.2
    ai_timeout_seconds: float = 25.0
    # Intentos fallidos o respuestas vacías del proveedor gratuito antes de enrutar a OpenAI
    ai_max_empty_responses: int = 3

    @model_validator(mode="after")
    def disable_telegram_when_off(self) -> "Settings":
        if not self.telegram_enabled:
            self.telegram_bot_token = ""
            self.telegram_main_channel_id = ""
            self.telegram_admin_channel_id = ""
            self.telegram_ops_chat_id = ""
            self.telegram_relay_enabled = False
        return self

    @model_validator(mode="after")
    def require_affiliate_tag_in_production(self) -> "Settings":
        # Sin tag, los enlaces de Amazon se publicarían sin afiliación (M8).
        self.amazon_affiliate_tag = (self.amazon_affiliate_tag or "").strip()
        if self.app_env == "production" and not self.amazon_affiliate_tag:
            raise ValueError("AMAZON_AFFILIATE_TAG es obligatorio con APP_ENV=production")
        return self

    @model_validator(mode="after")
    def forbid_wildcard_cors_in_production(self) -> "Settings":
        if self.app_env == "production" and "*" in self.cors_origins:
            raise ValueError(
                "CORS_ORIGINS no puede contener '*' con APP_ENV=production: "
                "define la lista exacta de dominios"
            )
        return self

    @field_validator("ai_fallback_models", mode="before")
    @classmethod
    def parse_ai_fallback_models(cls, v: str | list) -> list[str]:
        if isinstance(v, str):
            s = v.strip()
            if s.startswith("["):
                try:
                    parsed = json.loads(s)
                    if isinstance(parsed, list):
                        return [str(m).strip() for m in parsed if str(m).strip()]
                except json.JSONDecodeError:
                    pass
            return [m.strip() for m in s.split(",") if m.strip()]
        return v

    @property
    def effective_ai_base_url(self) -> str:
        """Devuelve la URL base configurada o la estándar de OpenAI si se usa OpenAI clásico."""
        if self.ai_base_url:
            return self.ai_base_url.rstrip("/")
        if self.openai_api_key:
            return "https://api.openai.com/v1"
        return "http://127.0.0.1:20128/v1"

    @property
    def effective_ai_api_key(self) -> str:
        """Devuelve la clave de API activa priorizando AI_API_KEY sobre OPENAI_API_KEY."""
        if self.ai_api_key:
            return self.ai_api_key
        if self.openai_api_key:
            return self.openai_api_key
        # Para endpoints locales (OmniRoute/Ollama/OpenCode local) un placeholder evita errores en el SDK
        return "local-no-key-required"

    @property
    def effective_ai_model(self) -> str:
        """Devuelve el modelo principal configurado o el modelo OpenAI si se usa OpenAI clásico."""
        if self.ai_model:
            return self.ai_model
        return self.openai_model or "omniroute/oc/deepseek-v4-flash-free"

    supabase_url: str = ""
    supabase_key: str = ""
    # Secreto HS256 legacy de Supabase Auth. Solo necesario si el proyecto
    # firmara los JWT con HS256; con claves asimétricas (ES256/RS256, el caso
    # actual) la verificación usa el JWKS público y esto puede quedar vacío.
    supabase_jwt_secret: str = ""
    database_url: str = ""

    @property
    def supabase_base_url(self) -> str:
        """URL base del proyecto Supabase, tolerando que el `.env` traiga `/rest/v1`."""
        return self.supabase_url.split("/rest/v1")[0].rstrip("/")

    @property
    def effective_analytics_hash_secret(self) -> str:
        return self.analytics_hash_secret or self.supabase_key

    # Interruptor general: false en local y en tests. Vaciar las variables no
    # basta (en PowerShell una variable vacía se borra y Settings vuelve a leer
    # el token real del .env).
    telegram_enabled: bool = True
    telegram_bot_token: str = ""
    telegram_main_channel_id: str = ""
    telegram_admin_channel_id: str = ""
    # Chat privado para avisos de operación (programaciones atrasadas). Nunca el
    # grupo de administración: es un aviso privado. Vacío → solo el log. Debe
    # ser un id positivo distinto de los canales; si no, no se envía nada y
    # queda un warning (overdue_watchdog.ops_chat_problem).
    telegram_ops_chat_id: str = ""
    # Mensajero: publica en el canal principal con la cuenta del dueño, que conserva
    # los iconos animados (docs/guides/MENSAJERO-SERVICIO.md). Apagado, todo sale por el bot.
    telegram_relay_enabled: bool = False
    telegram_relay_url: str = "http://buenchollo-mensajero:8080"
    telegram_relay_token: str = ""
    # Base de los enlaces a la web en avisos (canal Admin de Telegram).
    public_site_url: str = "https://buenchollotech.com"
    # Resumen «Los chollos de la semana» en el canal principal (domingos 22:32, Madrid).
    weekly_digest_enabled: bool = True
    # Imagen de cada chollo en Telegram: tarjeta «Simple claro» (deal_card.py) en
    # lugar de la foto tal cual. false → se publica la foto original como antes.
    deal_card_enabled: bool = True

    # Publicador automático del blog desde Google Drive (docs/guides/BLOG-AUTOPUBLICADOR.md).
    # Apagado por defecto: el job no hace nada hasta activarlo y autorizar Drive.
    blog_autopublish_enabled: bool = False
    # Autor de los artículos (user_id del perfil del dueño).
    blog_autopublish_author_id: str = ""
    # Modelo barato de OpenAI para elegir portada, confirmar productos y categoría.
    blog_autopublish_ai_model: str = "gpt-6-luna"
    # Para redactar la sección de un producto sustituto y ajustar menciones.
    blog_autopublish_writer_model: str = "gpt-6-luna"
    # Portada generada con IA cuando la carpeta no trae ninguna foto: el modelo de
    # imagen más barato disponible en la cuenta (~0,02-0,03 USD por portada en medium).
    blog_autopublish_cover_model: str = "gpt-image-2.5-flare"
    blog_autopublish_cover_quality: str = "medium"
    # Servidor rembg (contenedor buenchollo-rembg en el NAS).
    rembg_url: str = "http://buenchollo-rembg:7000"
    # OAuth de Drive del dueño (cliente «App de escritorio» + refresh token).
    google_drive_client_id: str = ""
    google_drive_client_secret: str = ""
    google_drive_refresh_token: str = ""
    # «BLOG Buenchollo/Sin publicar» y «BLOG Buenchollo/Publicados».
    blog_drive_pending_folder_id: str = "1mBZnXUpthyQqLNw-l-RLVDcn_5fjTt5N"
    blog_drive_published_folder_id: str = "10AV8PoU3JeRO3akJCDRvPW5Q-xoQ1KlM"

    # Instagram (feed): los chollos del canal principal de Telegram se publican
    # también allí (ver app/modules/instagram). Token de larga duración de la
    # API con inicio de sesión de Instagram; el job lo renueva y guarda en BD.
    instagram_enabled: bool = False
    instagram_access_token: str = ""
    # Id de la cuenta profesional (obligatorio con token de usuario del sistema,
    # «EAA…»; con token de Instagram se obtiene de /me).
    instagram_user_id: str = ""
    instagram_graph_version: str = "v23.0"
    # Canales de Telegram cuyos chollos van también a Instagram: main y/o admin.
    instagram_channels: str = "main"
    # Hashtags fijos, sin «#» (en un .env, «#» empieza un comentario).
    instagram_hashtags: str = "chollos ofertas tecnologia chollostecnologicos buenchollotech"
    # URL pública de esta API: Instagram descarga de aquí la imagen de cada post.
    public_api_url: str = "https://api.buenchollotech.com"

    # Página de Facebook: los chollos de los canales de Telegram de
    # FACEBOOK_CHANNELS se publican también allí (ver app/modules/facebook y
    # docs/guides/FACEBOOK.md). Token del usuario del sistema del porfolio
    # (EAA…, sin caducidad) con pages_manage_posts; de él sale el de la página.
    facebook_enabled: bool = False
    facebook_access_token: str = ""
    facebook_page_id: str = ""
    facebook_graph_version: str = "v23.0"
    # Canales de Telegram cuyos chollos van también a Facebook: main y/o admin.
    facebook_channels: str = "main"
    # Hashtags fijos, sin «#» (en un .env, «#» empieza un comentario).
    facebook_hashtags: str = "chollos ofertas tecnologia"
    # Aviso de afiliación al pie (en Facebook el enlace de compra se puede pulsar).
    facebook_disclosure: str = "ℹ️ Enlace de afiliado: si compras, podemos recibir una comisión sin coste extra para ti."

    # Canal de WhatsApp: los chollos de los canales de Telegram de
    # WHATSAPP_CHANNELS se publican también allí a través de la pasarela
    # `whatsapp-gateway` (contenedor propio, vinculado a la cuenta que
    # administra el Canal). Ver app/modules/whatsapp y docs/guides/WHATSAPP.md.
    whatsapp_enabled: bool = False
    whatsapp_gateway_url: str = "http://buenchollo-whatsapp:3000"
    whatsapp_gateway_token: str = ""
    # Enlace de invitación del Canal (https://whatsapp.com/channel/…) o su JID (…@newsletter).
    whatsapp_channel: str = ""
    # Canales de Telegram cuyos chollos van también a WhatsApp: main y/o admin.
    whatsapp_channels: str = "main,admin"
    # Ritmo: mínimo entre publicaciones y tope diario (hora de Madrid).
    whatsapp_min_interval_minutes: int = 20
    whatsapp_daily_limit: int = 15
    # Solo lo lee la pasarela (mismo .env): vincular con número en vez de QR.
    whatsapp_pairing_phone: str = ""

    # Publicación automática de chollos (docs/guides/PUBLICACION-AUTOMATICA.md). El
    # interruptor (apagado / prueba / en marcha) y las marcas se cambian en el
    # panel y viven en la BD; aquí solo están los ajustes finos.
    # Llamadas a Amazon al día de lo automático: total y, dentro de él, búsquedas.
    autopilot_amazon_daily_limit: int = 600
    autopilot_discovery_daily_limit: int = 450
    autopilot_targets_per_run: int = 6
    autopilot_pages_per_target: int = 2
    # Filtros: precio mínimo, descuento mínimo (y desde qué precio anterior baja) y máximo.
    autopilot_min_price: float = 12.0
    autopilot_min_discount: float = 20.0
    autopilot_min_discount_expensive: float = 15.0
    autopilot_expensive_from: float = 300.0
    autopilot_max_discount: float = 50.0
    # Días sin repetir un producto, contando tallas y colores como el mismo.
    autopilot_repeat_days: int = 7
    # De los chollos que vuelven tras terminar por fecha, cuántos entran al día en la
    # cola (los mejores). El resto vuelve solo a la web. 0 = ninguno entra.
    autopilot_dated_returns_per_day: int = Field(default=5, ge=0, le=100)
    # Horas entre dos automáticas «casi iguales» (misma marca y tipo de producto),
    # contando lo manual. 0 = sin esta regla.
    autopilot_similar_hours: int = Field(default=24, ge=0, le=720)
    # Horario (hora de España), hueco con lo manual y chollos en cola para ir cada
    # 15 o cada 30 minutos (con menos, cada 60).
    autopilot_start_hour: int = 8
    autopilot_end_hour: int = 24
    autopilot_manual_gap_minutes: int = 15
    autopilot_stock_for_15: int = 16
    autopilot_stock_for_30: int = 8
    # Modo prueba: publicaciones por activación y minutos entre ellas.
    autopilot_test_max_posts: int = 10
    autopilot_test_interval_minutes: int = 30
    autopilot_ai_model: str = "gpt-6-luna"
    # Autor de los chollos automáticos; vacío: el del publicador del blog.
    autopilot_author_id: str = ""
    # Tope diario de cada red para lo automático (cuenta el total del día y se
    # reparte por horas; lo manual nunca se frena). 0 = sin tope.
    whatsapp_auto_daily_total: int = 30
    facebook_auto_daily_total: int = 30
    instagram_auto_daily_total: int = 45

    # «Buscar en otras tiendas» (ADR-032). false la apaga: la web deja de ofrecerla.
    store_search_enabled: bool = True
    # Búsquedas en Amazon al día, aparte de las de las publicaciones. 0 = solo las demás tiendas.
    store_search_amazon_daily_limit: int = Field(default=150, ge=0, le=2000)
    # Tiendas de Awin (advertiser id, CSV) cuyas condiciones admiten un comparador.
    store_search_awin_advertisers: str = "124624"
    # De ellas, las que llevan el aviso «Disponibilidad y envío por confirmar en la tienda» (Carrefour, 25399).
    store_search_unconfirmed_advertisers: str = "25399"

    # Dominios extra (CSV) permitidos para enlaces de afiliado manuales del
    # blog, además de los ya soportados por defecto (ver domain/affiliate_domains.py).
    blog_affiliate_domains: str = ""

    # Destinatario de los avisos de nuevas propuestas de usuarios. Vacío = sin aviso.
    admin_notification_email: str = ""

    # ── Configuración de Correo Electrónico (Zoho Mail / SMTP) ──
    smtp_host: str = "smtp.zoho.eu"
    smtp_port: int = 465
    smtp_user: str = "info@buenchollotech.com"
    smtp_password: str = ""
    smtp_from_email: str = "info@buenchollotech.com"
    smtp_from_name: str = "BuenChollo Tech"
    smtp_reply_to: str = "contacto@buenchollotech.com"
    smtp_use_ssl: bool = True
    smtp_timeout_seconds: float = 10.0

    @property
    def amazon_effective_credential_version(self) -> str:
        """Return the configured Amazon credential version, accepting the legacy env name."""
        return self.amazon_credential_version or self.amazon_api_version



@lru_cache
def get_settings() -> Settings:
    """Return cached settings so dependencies share the same config."""
    return Settings()
