"""Favoritos con doble clic y cruce de alertas, contra PostgreSQL real. Hace COMMIT
(hacen falta dos conexiones): solo contra una BD desechable."""

import asyncio
import uuid
from urllib.parse import urlsplit

import pytest
import pytest_asyncio
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.config import get_settings
from app.modules.alerts.application.alert_matcher import AlertMatcher
from app.modules.alerts.domain.models import Alert
from app.modules.alerts.infrastructure.repository import AlertRepository
from app.modules.deals.domain.models import Deal, Favorite
from app.modules.deals.infrastructure.repository import DealRepository
from app.modules.notifications.domain.models import Notification
from app.modules.notifications.infrastructure.repository import NotificationRepository

_DB_URL = get_settings().database_url or ""

pytestmark = [
    pytest.mark.integration,
    pytest.mark.asyncio,
    pytest.mark.skipif("supabase" in (urlsplit(_DB_URL).hostname or ""), reason="solo contra una BD desechable"),
]


@pytest_asyncio.fixture
async def engine():
    engine = create_async_engine(_DB_URL, connect_args={"statement_cache_size": 0})
    yield engine
    await engine.dispose()


def _deal(asin: str) -> Deal:
    return Deal(title=f"Zumbador {asin}", slug=f"it-{asin.lower()}", current_price=10, external_id=asin,
                affiliate_url=f"https://www.amazon.es/dp/{asin}", status="active", images=[])


@pytest_asyncio.fixture
async def deal(engine):
    async with AsyncSession(engine, expire_on_commit=False) as session:
        entity = _deal("B0" + uuid.uuid4().hex[:8].upper())
        session.add(entity)
        await session.commit()
        yield entity
        await session.execute(delete(Deal).where(Deal.id == entity.id))
        await session.commit()


async def test_dos_altas_simultaneas_de_favorito_no_chocan(engine, deal):
    user = str(uuid.uuid4())
    async with AsyncSession(engine) as first, AsyncSession(engine) as second:
        await DealRepository(first).add_favorite(deal.id, user)
        # La segunda espera al commit de la primera y se encuentra la fila ya puesta.
        waiting = asyncio.create_task(DealRepository(second).add_favorite(deal.id, user))
        await asyncio.sleep(0.2)
        await first.commit()
        await waiting
        await second.commit()
        rows = await second.scalar(
            select(func.count()).select_from(Favorite).where(Favorite.deal_id == deal.id, Favorite.user_id == user)
        )
    assert rows == 1


async def test_el_cruce_de_alertas_avisa_una_vez_a_cada_una(engine, deal):
    async with AsyncSession(engine, expire_on_commit=False) as session:
        alerts = [Alert(user_id=str(uuid.uuid4()), name=f"Alerta {n}", keyword=deal.title) for n in range(3)]
        session.add_all(alerts)
        await session.flush()
        matcher = AlertMatcher(AlertRepository(session), NotificationRepository(session))

        assert await matcher.notify_matching_alerts(deal) == 3
        assert await matcher.notify_matching_alerts(deal) == 0

        notified = (await session.execute(
            select(Notification.user_id, Notification.alert_id).where(Notification.deal_id == deal.id)
        )).all()
        assert sorted(map(tuple, notified)) == sorted((a.user_id, a.id) for a in alerts)
        assert all(a.last_triggered_at is not None for a in alerts)
        await session.rollback()


async def test_la_bd_no_admite_dos_chollos_con_el_mismo_asin(engine, deal):
    async with AsyncSession(engine) as session:
        other = _deal(deal.external_id)
        other.slug += "-otro"
        session.add(other)
        with pytest.raises(IntegrityError, match="uq_deals_external_id"):
            await session.flush()
        await session.rollback()
