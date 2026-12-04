"""Dos «Programar» simultáneos del mismo chollo contra PostgreSQL real.

Cada petición usa su propia conexión y transacción, como dos requests de la
API. Solo una puede dejar el chollo programado; la otra recibe
DealAlreadyScheduled (antes: dos programaciones, una sobrescrita o un 500).
Requiere DATABASE_URL; se ejecuta en el job de integración del CI.
"""

import asyncio
import uuid
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.config import get_settings
from app.modules.deals.application.deal_service import DealService
from app.modules.deals.domain.models import Deal
from app.modules.deals.infrastructure.repository import DealRepository
from app.modules.scheduled_deals.application.schedule_service import ScheduleService
from app.modules.scheduled_deals.domain.exceptions import DealAlreadyScheduled
from app.modules.scheduled_deals.domain.models import ScheduledDeal, ScheduledDealStatus
from app.modules.scheduled_deals.infrastructure.repository import ScheduledDealRepository

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


@pytest_asyncio.fixture
async def engine():
    engine = create_async_engine(
        get_settings().database_url, connect_args={"statement_cache_size": 0}
    )
    yield engine
    await engine.dispose()


class _Barrier:
    """Hace coincidir a las dos peticiones justo después de leer la
    programación previa (el punto de la carrera). Con el bloqueo, la segunda
    no llega hasta que la primera confirma: la espera caduca y sigue sola."""

    def __init__(self, parties: int = 2, timeout: float = 1.0):
        self.parties, self.timeout, self.arrived = parties, timeout, 0
        self.event = asyncio.Event()

    async def wait(self) -> None:
        self.arrived += 1
        if self.arrived >= self.parties:
            self.event.set()
        try:
            await asyncio.wait_for(self.event.wait(), self.timeout)
        except asyncio.TimeoutError:
            pass


class _RacingRepo(ScheduledDealRepository):
    def __init__(self, session, barrier: _Barrier):
        super().__init__(session)
        self.barrier = barrier

    async def get_by_deal_id(self, deal_id: str):
        found = await super().get_by_deal_id(deal_id)
        await self.barrier.wait()
        return found


def _asin() -> str:
    return "BC" + uuid.uuid4().hex[:8].upper()


@pytest_asyncio.fixture
async def existing_deal(engine, request):
    """Chollo ya confirmado en la BD (las dos peticiones deben verlo)."""
    status, previous = request.param
    asin = _asin()
    async with AsyncSession(engine, expire_on_commit=False) as session:
        deal = Deal(
            title=f"Concurrencia {asin}",
            slug=f"concurrencia-{asin.lower()}",
            current_price=50,
            affiliate_url=f"https://www.amazon.es/dp/{asin}",
            status=status,
            external_id=asin,
            images=[],
        )
        session.add(deal)
        await session.flush()
        if previous:
            session.add(
                ScheduledDeal(
                    deal_id=deal.id, asin=asin, web_ready=False, title=deal.title,
                    telegram_text="antes", offer_price=60,
                    affiliate_url=deal.affiliate_url,
                    scheduled_at=datetime.now(timezone.utc) - timedelta(days=3),
                    status=ScheduledDealStatus.PUBLISHED,
                )
            )
        await session.commit()
    yield deal
    async with AsyncSession(engine) as session:
        await session.execute(delete(Deal).where(Deal.id == deal.id))
        await session.commit()


async def _schedule(engine, deal: Deal, price: int, barrier: _Barrier):
    """Una petición completa: su propia sesión, programar y confirmar."""
    slot = (datetime.now(timezone.utc) + timedelta(days=1)).replace(
        minute=0, second=0, microsecond=0
    )
    async with AsyncSession(engine, expire_on_commit=False) as session:
        service = ScheduleService(
            _RacingRepo(session, barrier), DealService(DealRepository(session))
        )
        try:
            await service.create(
                {
                    "asin": deal.external_id, "title": deal.title, "offer_price": price,
                    "affiliate_url": deal.affiliate_url, "telegram_text": f"por {price} €",
                    "scheduled_at": slot, "deal_id": deal.id,
                },
                str(uuid.uuid4()),
            )
            await session.commit()
            return price
        except Exception as exc:
            await session.rollback()
            return exc


@pytest.mark.parametrize(
    "existing_deal",
    [("draft", False), ("active", True)],
    ids=["borrador-sin-fila", "publicado-con-fila-publicada"],
    indirect=True,
)
async def test_dos_programaciones_simultaneas_solo_una_gana(engine, existing_deal):
    barrier = _Barrier()
    results = await asyncio.gather(
        _schedule(engine, existing_deal, 40, barrier),
        _schedule(engine, existing_deal, 30, barrier),
    )

    winners = [r for r in results if isinstance(r, int)]
    losers = [r for r in results if not isinstance(r, int)]
    assert len(winners) == 1, results
    assert len(losers) == 1 and isinstance(losers[0], DealAlreadyScheduled), results

    async with AsyncSession(engine) as session:
        rows = (
            await session.execute(
                select(ScheduledDeal).where(ScheduledDeal.deal_id == existing_deal.id)
            )
        ).scalars().all()
    assert len(rows) == 1
    assert rows[0].status == ScheduledDealStatus.SCHEDULED
    # La programación que queda es la de la petición que ganó, intacta.
    assert float(rows[0].offer_price) == winners[0]
