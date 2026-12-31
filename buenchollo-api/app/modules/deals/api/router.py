import logging
from datetime import datetime
from typing import Literal
from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession
from app.core import events
from app.core.audit import audit_log
from app.core.database import get_db
from app.core.rate_limit import enforce_ip_limit, limiter
from app.modules.deals.infrastructure.repository import DealRepository
from app.modules.deals.application.deal_service import DealService
from app.modules.deals.application.new_deals import count_new_since
from app.modules.deals.application.search_deals import find_deals, find_deals_page
from app.modules.deals.application.weekly_top import WEEKLY_TOP_MAX, weekly_top
from app.modules.deals.domain.exceptions import DealNotFound
from app.modules.deals.api.schemas import (
    DealSitemapEntry,
    DealCardResponse,
    DealAdminResponse,
    DealCreate,
    DealDetailResponse,
    DealPageResponse,
    NewCountResponse,
    DealUpdate,
    VoteRequest,
    VoteResponse,
)
from app.core.security import require_admin, get_current_user
from app.modules.alerts.infrastructure.repository import AlertRepository
from app.modules.alerts.application.alert_matcher import AlertMatcher
from app.modules.catalog.infrastructure.repository import CatalogRepository
from app.modules.notifications.infrastructure.repository import NotificationRepository
from app.modules.affiliates.application.programs import PublicationGuard
from app.modules.affiliates.infrastructure.repository import AffiliateRepository

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/deals", tags=["deals"])


def get_deal_repository(db: AsyncSession = Depends(get_db)) -> DealRepository:
    return DealRepository(db)


def get_deal_page_repository(db: AsyncSession = Depends(get_db, scope="function")) -> DealRepository:
    """Suelta la conexión antes de las tareas en segundo plano: registrar una
    búsqueda sin resultado usa otra y, con el pool lleno, se esperarían entre sí.
    Solo para rutas sin otra dependencia de `get_db`, o abrirían dos sesiones."""
    return DealRepository(db)


def limit_text_search(request: Request, search: str | None = None) -> None:
    """Las búsquedas por texto cuestan más que un listado. Los listados no se
    limitan: los pide el servidor de la web, que puede compartir IP."""
    if search and search.strip():
        enforce_ip_limit(request, "60/minute", "deal-search")


def get_deal_service(db: AsyncSession = Depends(get_db)) -> DealService:
    """Construye DealService con su repo y AlertMatcher inyectado. Toda la
    orquestación (incluida la notificación de alertas) queda en la capa de
    aplicación; el router se limita a hablar HTTP."""
    repo = DealRepository(db)
    matcher = AlertMatcher(AlertRepository(db), NotificationRepository(db))
    guard = PublicationGuard(AffiliateRepository(db))
    return DealService(repo, matcher, CatalogRepository(db), publication_guard=guard)


# ── Endpoints públicos ────────────────────────────────────────────────────────

@router.get("/sitemap", response_model=list[DealSitemapEntry])
async def get_deals_sitemap(repo: DealRepository = Depends(get_deal_repository)):
    """Entradas del sitemap web (activos y sin oferta). Declarada antes de
    `/{slug}` para que esa ruta no la capture."""
    return await repo.get_sitemap_entries()


@router.get("/latest", response_model=list[DealCardResponse])
async def get_latest_deals(
    limit: int = Query(8, ge=1, le=50),
    repo: DealRepository = Depends(get_deal_repository)
):
    return await repo.get_latest_active(limit=limit)


@router.get("/new-count", response_model=NewCountResponse)
@limiter.limit("60/minute")
async def count_new_deals(
    request: Request,
    since: datetime = Query(..., description="Última visita del usuario (ISO 8601)"),
    repo: DealRepository = Depends(get_deal_repository),
):
    """Cuántos chollos activos hay nuevos desde la última visita (la web guarda
    esa fecha en el navegador, sin cuenta)."""
    return {"count": await count_new_since(repo, since)}


@router.get("/weekly-top", response_model=list[DealCardResponse])
@limiter.limit("60/minute")
async def get_weekly_top(
    request: Request,
    limit: int = Query(WEEKLY_TOP_MAX, ge=1, le=WEEKLY_TOP_MAX),
    repo: DealRepository = Depends(get_deal_repository),
    db: AsyncSession = Depends(get_db),
):
    """«Top de la semana»: activos con más descuento de los últimos 7 días
    naturales (hora de Madrid). El mismo ranking que el resumen del domingo."""
    return await weekly_top(repo, PublicationGuard(AffiliateRepository(db)), limit)


@router.get("/popular", response_model=list[DealCardResponse])
async def get_popular_deals(
    limit: int = Query(4, ge=1, le=50),
    repo: DealRepository = Depends(get_deal_repository)
):
    return await repo.get_popular_active(limit=limit)


@router.get("", response_model=list[DealCardResponse], dependencies=[Depends(limit_text_search)])
async def search_deals(
    category_id: str | None = None,
    subcategory_id: str | None = None,
    store_id: str | None = None,
    search: str | None = None,
    min_price: float | None = Query(None, ge=0),
    max_price: float | None = Query(None, ge=0),
    min_discount: int | None = Query(None, ge=0, le=100),
    sort: Literal["recent", "popular", "discount", "price_asc"] = "recent",
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    include_expired: bool = False,
    repo: DealRepository = Depends(get_deal_repository)
):
    """`include_expired`: incluye las fichas «Sin oferta» (detrás de las ofertas
    vigentes y con `status` para identificarlas), salvo con `min_discount`."""
    return await find_deals(
        repo,
        include_expired=include_expired,
        category_id=category_id,
        subcategory_id=subcategory_id,
        store_id=store_id,
        search=search,
        min_price=min_price,
        max_price=max_price,
        min_discount=min_discount,
        sort=sort,
        limit=limit,
        offset=offset,
    )


@router.get("/page", response_model=DealPageResponse, dependencies=[Depends(limit_text_search)])
async def get_deals_page(
    background_tasks: BackgroundTasks,
    category_id: str | None = None,
    subcategory_id: str | None = None,
    store_id: str | None = None,
    search: str | None = None,
    min_price: float | None = Query(None, ge=0),
    max_price: float | None = Query(None, ge=0),
    min_discount: int | None = Query(None, ge=0, le=100),
    sort: Literal["recent", "popular", "discount", "price_asc"] = "popular",
    page: int = Query(1, ge=1),
    page_size: int = Query(30, ge=1, le=48),
    include_expired: bool = False,
    repo: DealRepository = Depends(get_deal_page_repository),
):
    """Pagina estable de chollos filtrados, con total para el paginador.
    `include_expired`: también las fichas «Sin oferta», siempre detrás de las
    ofertas vigentes; con `min_discount` no, porque no tienen descuento."""
    filters = {
        "include_expired": include_expired,
        "category_id": category_id,
        "subcategory_id": subcategory_id,
        "store_id": store_id,
        "search": search,
        "min_price": min_price,
        "max_price": max_price,
        "min_discount": min_discount,
    }
    def record_miss(text: str) -> None:
        # Tras responder: registrar la demanda nunca retrasa ni rompe la búsqueda.
        background_tasks.add_task(events.publish, events.SearchMissed(text=text))

    result = await find_deals_page(repo, record_miss, filters, sort=sort, page=page, page_size=page_size)
    return DealPageResponse(
        items=result.items,
        page=result.page,
        page_size=page_size,
        total=result.total,
        total_pages=result.total_pages,
    )


# ── Endpoints autenticados ────────────────────────────────────────────────────

@router.get("/favorites", response_model=list[DealCardResponse])
async def get_favorites(
    repo: DealRepository = Depends(get_deal_repository),
    current_user=Depends(get_current_user),
):
    return await repo.get_favorites(str(current_user.id))


@router.get("/{deal_id}/favorite")
async def get_favorite_status(
    deal_id: str,
    repo: DealRepository = Depends(get_deal_repository),
    current_user=Depends(get_current_user),
) -> dict:
    is_fav = await repo.is_favorite(deal_id, str(current_user.id))
    return {"is_favorited": is_fav}


@router.post("/{deal_id}/favorite")
async def toggle_favorite(
    deal_id: str,
    repo: DealRepository = Depends(get_deal_repository),
    current_user=Depends(get_current_user),
) -> dict:
    user_id = str(current_user.id)
    deal = await repo.get_by_id(deal_id)
    if not deal:
        raise DealNotFound(deal_id)
    if await repo.is_favorite(deal_id, user_id):
        await repo.remove_favorite(deal_id, user_id)
        return {"is_favorited": False}
    await repo.add_favorite(deal_id, user_id)
    return {"is_favorited": True}


@router.post("/{deal_id}/vote", response_model=VoteResponse)
@limiter.limit("30/minute")  # anti-spam de votos
async def vote_on_deal(
    request: Request,
    deal_id: str,
    vote_in: VoteRequest,
    service: DealService = Depends(get_deal_service),
    current_user=Depends(get_current_user),
):
    deal = await service.repo.get_by_id(deal_id)
    if not deal:
        raise DealNotFound(deal_id)
    result = await service.process_vote(deal_id, str(current_user.id), vote_in.vote)
    return VoteResponse(**result)


@router.get("/{deal_id}/my-vote")
async def get_my_vote(
    deal_id: str,
    repo: DealRepository = Depends(get_deal_repository),
    current_user=Depends(get_current_user),
) -> dict:
    my_vote = await repo.get_user_vote(deal_id, str(current_user.id))
    return {"my_vote": my_vote or 0}


@router.get("/my-votes")
async def get_my_votes_bulk(
    ids: str = Query(..., description="IDs de chollos separados por coma"),
    repo: DealRepository = Depends(get_deal_repository),
    current_user=Depends(get_current_user),
) -> dict[str, int]:
    """Votos del usuario actual para un lote de chollos (grid de portada/explorar),
    evitando una petición por tarjeta."""
    deal_ids = [d for d in ids.split(",") if d]
    return await repo.get_user_votes_bulk(deal_ids, str(current_user.id))


@router.post("/{deal_id}/click")
@limiter.limit("60/minute")  # anti-spam de contadores; endpoint público sin auth
async def track_click(
    request: Request,
    deal_id: str,
    repo: DealRepository = Depends(get_deal_repository),
) -> dict:
    """Incrementa el contador de clicks del chollo. Endpoint público (lo dispara
    cualquier visitante al pulsar el enlace de afiliado)."""
    new_count = await repo.increment_click_count(deal_id)
    if new_count is None:
        raise DealNotFound(deal_id)
    return {"click_count": new_count}


@router.get("/{slug}", response_model=DealDetailResponse)
async def get_deal_by_slug(
    slug: str,
    repo: DealRepository = Depends(get_deal_repository)
):
    deal = await repo.get_by_slug(slug)
    if not deal:
        raise DealNotFound(slug)
    return deal


# ── Endpoints admin ───────────────────────────────────────────────────────────

@router.get("/admin/all", response_model=list[DealAdminResponse])
async def get_all_admin_deals(
    status: str | None = None,
    q: str | None = Query(None, max_length=120),
    limit: int = Query(200, ge=1, le=500),
    offset: int = Query(0, ge=0),
    repo: DealRepository = Depends(get_deal_repository),
    _auth=Depends(require_admin)
):
    return await repo.get_all_admin(status=status, limit=limit, offset=offset, q=q)


@router.get("/admin/counts", response_model=dict[str, int])
async def get_admin_deal_counts(
    q: str | None = Query(None, max_length=120),
    repo: DealRepository = Depends(get_deal_repository),
    _auth=Depends(require_admin)
):
    """Chollos por estado (`all` = total), para las pestañas del listado admin."""
    return await repo.count_admin_by_status(q=q)


@router.get("/admin/{deal_id}", response_model=DealAdminResponse)
async def get_admin_deal(
    deal_id: str,
    repo: DealRepository = Depends(get_deal_repository),
    _auth=Depends(require_admin),
):
    """Un chollo concreto para editarlo aunque no esté en el listado (que solo
    trae los más recientes)."""
    deal = await repo.get_by_id(deal_id)
    if not deal:
        raise DealNotFound(deal_id)
    return deal


@router.post("/admin", response_model=DealAdminResponse)
async def create_deal(
    deal_in: DealCreate,
    db: AsyncSession = Depends(get_db),
    service: DealService = Depends(get_deal_service),
    current_user=Depends(require_admin),
):
    payload = deal_in.model_dump(exclude_none=True)
    created = await service.create_deal(payload, str(current_user.id))
    await audit_log(
        db,
        user_id=str(current_user.id),
        action="deal.create",
        target_type="deal",
        target_id=str(created.id),
        payload={"title": created.title, "status": created.status, "store_id": payload.get("store_id")},
    )
    return created


@router.put("/admin/{deal_id}", response_model=DealAdminResponse)
async def update_deal(
    deal_id: str,
    deal_in: DealUpdate,
    db: AsyncSession = Depends(get_db),
    service: DealService = Depends(get_deal_service),
    current_user=Depends(require_admin),
):
    diff = deal_in.model_dump(exclude_unset=True)
    updated = await service.update_deal(deal_id, diff)
    if not updated:
        raise DealNotFound(deal_id)
    await audit_log(
        db,
        user_id=str(current_user.id),
        action="deal.update",
        target_type="deal",
        target_id=deal_id,
        payload={"changed_fields": list(diff.keys())},
    )
    return updated


@router.delete("/admin/{deal_id}", status_code=204)
async def delete_deal(
    deal_id: str,
    db: AsyncSession = Depends(get_db),
    service: DealService = Depends(get_deal_service),
    current_user=Depends(require_admin),
):
    deleted = await service.delete_deal(deal_id)
    if not deleted:
        raise DealNotFound(deal_id)
    await audit_log(
        db,
        user_id=str(current_user.id),
        action="deal.delete",
        target_type="deal",
        target_id=deal_id,
    )
