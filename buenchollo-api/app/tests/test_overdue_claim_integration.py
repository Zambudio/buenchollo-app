"""`ScheduledDealRepository.claim_overdue` contra PostgreSQL real.

Marca en la misma sentencia las programaciones atrasadas de las que se avisa,
para que dos procesos de la API (uvicorn --workers 2) no avisen dos veces ni
se avise en cada tick. Requiere DATABASE_URL; se ejecuta en el job de
integración del CI.
"""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.config import get_settings
from app.modules.deals.domain.models import Deal
from app.modules.scheduled_deals.domain.models import ScheduledDeal, ScheduledDealStatus
from app.modules.scheduled_deals.infrastructure.repository import ScheduledDealRepository

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

NOW = datetime.now(timezone.utc).replace(microsecond=0)
CUTOFF = NOW - timedelta(minutes=15)


@pytest_asyncio.fixture
async def engine():
    engine = create_async_engine(get_settings().database_url, connect_args={"statement_cache_size": 0})
    yield engine
    await engine.dispose()


@pytest_asyncio.fixture
async def schedules(engine):
    """Una programación por caso: atrasada, reciente, ya publicada y enviada sin saber si salió."""
    cases = {
        "atrasada": (NOW - timedelta(minutes=40), ScheduledDealStatus.SCHEDULED),
        "reciente": (NOW - timedelta(minutes=5), ScheduledDealStatus.SCHEDULED),
        "publicada": (NOW - timedelta(minutes=40), ScheduledDealStatus.PUBLISHED),
        "comprobándose": (NOW - timedelta(minutes=16), ScheduledDealStatus.SCHEDULED),
    }
    titles, deal_ids = {}, []
    async with AsyncSession(engine, expire_on_commit=False) as session:
        for name, (when, status) in cases.items():
            asin = "OD" + uuid.uuid4().hex[:8].upper()
            deal = Deal(
                title=f"Atraso {name} {asin}", slug=f"atraso-{name}-{asin.lower()}", current_price=50,
                affiliate_url=f"https://www.amazon.es/dp/{asin}", status="scheduled",
                external_id=asin, images=[],
            )
            session.add(deal)
            await session.flush()
            session.add(ScheduledDeal(
                deal_id=deal.id, asin=asin, title=deal.title, telegram_text="x", offer_price=50,
                affiliate_url=deal.affiliate_url, scheduled_at=when, status=status,
                claimed_at=NOW - timedelta(minutes=14) if name == "comprobándose" else None,
            ))
            titles[name] = deal.title
            deal_ids.append(deal.id)
        await session.commit()
    yield titles
    async with AsyncSession(engine) as session:
        await session.execute(delete(Deal).where(Deal.id.in_(deal_ids)))
        await session.commit()


async def _claim(engine, cutoff=CUTOFF, now=NOW) -> set[str]:
    async with AsyncSession(engine) as session:
        claimed = await ScheduledDealRepository(session).claim_overdue(cutoff, now)
        await session.commit()
    return {row.title for row in claimed}


async def test_solo_reclama_las_atrasadas_y_una_sola_vez(engine, schedules):
    first = await _claim(engine)
    assert schedules["atrasada"] in first
    assert schedules["reciente"] not in first
    assert schedules["publicada"] not in first
    assert schedules["comprobándose"] not in first

    assert schedules["atrasada"] not in await _claim(engine)


async def test_reprogramada_y_otra_vez_atrasada_vuelve_a_avisar(engine, schedules):
    await _claim(engine)
    later = NOW + timedelta(hours=2)
    async with AsyncSession(engine) as session:
        repo = ScheduledDealRepository(session)
        for row in await repo.list_between(NOW - timedelta(days=1), later):
            if row.title == schedules["atrasada"]:
                row.scheduled_at = NOW + timedelta(hours=1)
        await session.commit()

    assert schedules["atrasada"] in await _claim(engine, cutoff=later - timedelta(minutes=15), now=later)
