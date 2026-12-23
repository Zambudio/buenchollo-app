"""«Buscar en otras tiendas» (ADR-032). Público y sin cuenta."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.exceptions import ServiceUnavailableError, ValidationError
from app.core.rate_limit import enforce_ip_limit
from app.modules.store_search import factory
from app.modules.store_search.api.schemas import (
    AmazonBlock,
    AmazonOffer,
    ClickRequest,
    OtherOffer,
    OtherStore,
    SearchAvailability,
    StoreSearchRequest,
    StoreSearchResponse,
)
from app.modules.store_search.application.search import search_stores
from app.modules.store_search.domain.click_token import sign, verify
from app.modules.store_search.domain.query import clean_query
from app.modules.store_search.infrastructure.repository import StoreSearchRepository

router = APIRouter(prefix="/store-search", tags=["store-search"])


class StoreSearchDisabledError(ServiceUnavailableError):
    pass


def limit_search(request: Request) -> None:
    enforce_ip_limit(request, "6/minute", "store-search")
    enforce_ip_limit(request, "40/day", "store-search")


def limit_click(request: Request) -> None:
    enforce_ip_limit(request, "30/minute", "store-search-click")


@router.get("/status", response_model=SearchAvailability)
async def get_availability(settings: Settings = Depends(get_settings)):
    return {"enabled": settings.store_search_enabled}


@router.post("", response_model=StoreSearchResponse, dependencies=[Depends(limit_search)])
async def search(payload: StoreSearchRequest, settings: Settings = Depends(get_settings)):
    """POST a propósito: un robot que siga enlaces nunca gasta la cuota de Amazon."""
    if not settings.store_search_enabled:
        raise StoreSearchDisabledError("La búsqueda en otras tiendas no está disponible ahora.")
    result = await search_stores(clean_query(payload.query), factory.amazon_source(), factory.other_sources())
    secret, today = settings.effective_analytics_hash_secret, datetime.now(timezone.utc).date()
    amazon = result.amazon
    return StoreSearchResponse(
        query=result.query,
        amazon=AmazonBlock(
            status=amazon.status,
            checked_at=amazon.updated_at,
            offers=[
                AmazonOffer(
                    title=o.title, url=o.url, click_token=sign(secret, amazon.key, o.url, today),
                    new_price=o.price, used_price=o.used_price, refurbished=o.refurbished,
                    image_url=o.image_url,
                )
                for o in amazon.offers
            ],
        ),
        stores=[OtherStore(key=s.key, name=s.name, status=s.status, updated_at=s.updated_at) for s in result.stores],
        offers=[
            OtherOffer(
                store=s.key, store_name=s.name, title=o.title, url=o.url,
                click_token=sign(secret, s.key, o.url, today),
                price=o.price, shipping=o.shipping, in_stock=o.in_stock, refurbished=o.refurbished,
                unconfirmed=o.unconfirmed, updated_at=o.updated_at or s.updated_at,
            )
            for s, o in result.offers
        ],
    )


@router.post("/click", status_code=204, dependencies=[Depends(limit_click)])
async def track_click(
    payload: ClickRequest, settings: Settings = Depends(get_settings), db: AsyncSession = Depends(get_db)
):
    """Suma un clic de esa tienda hoy. No redirige: el enlace va directo a la tienda."""
    today = datetime.now(timezone.utc).date()
    if not verify(settings.effective_analytics_hash_secret, payload.store, payload.url, payload.token, today):
        raise ValidationError("Enlace no reconocido")
    await StoreSearchRepository(db).add_click(payload.store, today)
    return Response(status_code=204)
