"""Revisión diaria sobre una ficha que se agotó, dejó de revisarse y ha vuelto a
publicarse: el plazo de borrado no puede contar desde la vez anterior. PostgreSQL
real, en una transacción que se revierte."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.config import get_settings
from app.modules.catalog.domain.models import ProductListing
from app.modules.catalog.infrastructure.repository import CatalogRepository
from app.modules.deals.application.deal_service import DealService
from app.modules.deals.domain.models import Deal
from app.modules.deals.infrastructure.repository import DealRepository
from app.modules.scheduled_tasks.application.price_check_handler import PriceCheckHandler

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

CONFIG = {"purge_after_days": 30}
NOW = datetime.now(timezone.utc)
SOLD_OUT_AT = NOW - timedelta(days=40)


class SoldOut:
    """Amazon ya no devuelve ninguno de los productos."""

    def get_product_previews(self, asins):
        return dict.fromkeys(asins)


@pytest_asyncio.fixture
async def session():
    engine = create_async_engine(get_settings().database_url, connect_args={"statement_cache_size": 0})
    conn = await engine.connect()
    trans = await conn.begin()
    try:
        yield AsyncSession(bind=conn, expire_on_commit=False)
    finally:
        await trans.rollback()
        await conn.close()
        await engine.dispose()


async def _review(session, deal, now) -> bool:
    """Una pasada completa de la revisión, solo con esta ficha. Devuelve si la consultó."""
    repo = CatalogRepository(session)
    pairs = [pair for pair in await repo.get_checkable() if pair[0].id == deal.listing_id]
    handler = PriceCheckHandler(SoldOut(), repo, sleep=lambda _seconds: None)
    await handler.apply(handler.fetch(pairs), CONFIG, now)
    await session.flush()
    return bool(pairs)


async def _exists(session, deal_id) -> bool:
    return (await session.execute(select(Deal.id).where(Deal.id == deal_id))).scalar() is not None


@pytest_asyncio.fixture
async def forgotten(session) -> Deal:
    """Chollo automático agotado hace 40 días, que la revisión ya no consulta."""
    asin = "B0" + uuid.uuid4().hex[:8].upper()
    deal = Deal(
        title=f"Producto {asin}", slug=f"producto-{asin.lower()}", current_price=50, source="auto", status="active",
        affiliate_url=f"https://www.amazon.es/dp/{asin}?tag=x", external_id=asin, images=[], published_at=NOW,
    )
    session.add(deal)
    await session.flush()
    await CatalogRepository(session).link_new_deal(deal)
    assert await _review(session, deal, SOLD_OUT_AT)
    deal.published_at = SOLD_OUT_AT - timedelta(days=1)
    await session.flush()
    assert deal.status == "expired"
    assert not await _review(session, deal, NOW), "a los 30 días deja de revisarse"
    return deal


async def test_no_borra_la_ficha_republicada_que_se_agota_otra_vez(session, forgotten):
    # Lo que escribe el worker de programaciones al publicar.
    forgotten.status, forgotten.published_at = "active", NOW - timedelta(hours=12)
    await session.flush()

    await _review(session, forgotten, NOW)

    assert await _exists(session, forgotten.id)
    assert forgotten.status == "expired"
    listing = await session.get(ProductListing, forgotten.listing_id)
    assert listing.unavailable_since == NOW

    await _review(session, forgotten, NOW + timedelta(days=29))
    assert await _exists(session, forgotten.id)
    await _review(session, forgotten, NOW + timedelta(days=30))
    assert not await _exists(session, forgotten.id), "el plazo completo sí la borra"


async def test_no_borra_la_ficha_reprogramada_que_aun_no_ha_salido(session, forgotten):
    service = DealService(DealRepository(session), catalog=CatalogRepository(session))
    await service.create_deal({
        "title": forgotten.title, "current_price": 45, "affiliate_url": forgotten.affiliate_url,
        "external_id": forgotten.external_id, "status": "scheduled", "source": "auto",
    }, None)

    assert await _review(session, forgotten, NOW)

    assert await _exists(session, forgotten.id)


async def test_no_borra_la_ficha_reactivada_a_mano(session, forgotten):
    service = DealService(DealRepository(session), catalog=CatalogRepository(session))
    await service.update_deal(forgotten.id, {"status": "active"})

    assert await _review(session, forgotten, NOW)

    assert await _exists(session, forgotten.id)


async def test_no_borra_el_borrador_publicado_a_mano(session, forgotten):
    listing = await session.get(ProductListing, forgotten.listing_id)
    forgotten.status, forgotten.parked_reason = "draft", "out_of_stock"
    listing.unavailable_since = NOW - timedelta(days=30)
    await session.flush()
    service = DealService(DealRepository(session), catalog=CatalogRepository(session))
    await service.update_deal(forgotten.id, {"status": "active"})
    await session.refresh(listing)

    assert await _review(session, forgotten, NOW)

    assert await _exists(session, forgotten.id)
    assert forgotten.status == "expired" and listing.unavailable_since == NOW


async def test_no_borra_la_ficha_republicada_durante_la_revision(session, forgotten):
    listing = await session.get(ProductListing, forgotten.listing_id)
    handler = PriceCheckHandler(SoldOut(), CatalogRepository(session), sleep=lambda _seconds: None)
    checks = handler.fetch([(listing, forgotten)])
    # Mientras responde Amazon, el panel la republica: la revisión sigue con los datos viejos.
    for change in (
        update(Deal).where(Deal.id == forgotten.id).values(status="active", published_at=NOW),
        update(ProductListing).where(ProductListing.id == listing.id).values(unavailable_since=None),
    ):
        await session.execute(change.execution_options(synchronize_session=False))

    assert await handler.apply(checks, CONFIG, NOW) == []

    assert await _exists(session, forgotten.id)
    # Al día siguiente sigue agotada: se retira la oferta y el plazo empieza ahí.
    await session.refresh(forgotten)
    await session.refresh(listing)
    tomorrow = NOW + timedelta(days=1)
    assert await _review(session, forgotten, tomorrow)
    await session.refresh(listing)
    assert forgotten.status == "expired" and listing.unavailable_since == tomorrow
