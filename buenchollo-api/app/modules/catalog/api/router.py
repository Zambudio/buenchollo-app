from dataclasses import asdict
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.rate_limit import limiter
from app.modules.catalog.api.schemas import PriceHistoryResponse
from app.modules.catalog.application.price_history_service import PriceHistoryService
from app.modules.catalog.domain.price_history import DEFAULT_WINDOW_DAYS
from app.modules.catalog.infrastructure.repository import CatalogRepository

router = APIRouter(prefix="/catalog", tags=["catalog"])

def get_price_history_service(db: AsyncSession = Depends(get_db)) -> PriceHistoryService:
    return PriceHistoryService(CatalogRepository(db))


@router.get("/products/{product_id}/price-history", response_model=PriceHistoryResponse)
@limiter.limit("60/minute")
async def price_history(
    request: Request,
    product_id: UUID,
    days: int = Query(DEFAULT_WINDOW_DAYS, ge=7, le=365),
    service: PriceHistoryService = Depends(get_price_history_service),
):
    """Histórico de precios del producto (todas sus tiendas): puntos de los
    últimos `days` días y estadísticas (el mínimo histórico abarca todo)."""
    view = await service.get(str(product_id), days)
    return {
        "product_id": view.product_id,
        "stats": asdict(view.stats),
        "points": [
            {"date": p.observed_on, "price": p.price, "low_price": p.low_price, "store_id": p.store_id}
            for p in view.points
        ],
    }
