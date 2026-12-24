"""Como mucho tres avisos sueltos de alertas por persona y día; el resto, en uno agrupado
(ADR-035). Contra PostgreSQL real; todos los usuarios son inventados."""

import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, text, update

from app.core.database import get_db
from app.core.security import get_current_user
from app.main import app
from app.modules.alerts.application import alert_matcher
from app.modules.alerts.application.alert_matcher import AlertMatcher
from app.modules.alerts.domain.models import Alert
from app.modules.alerts.infrastructure import repository
from app.modules.alerts.infrastructure.repository import AlertRepository
from app.modules.catalog.infrastructure.repository import CatalogRepository
from app.modules.deals.application.deal_service import DealService
from app.modules.deals.domain.models import Deal
from app.modules.deals.infrastructure.repository import DealRepository
from app.modules.notifications.domain.models import Notification
from app.modules.notifications.infrastructure.repository import NotificationRepository
from app.tests.test_autopilot_flow_integration import pytestmark, world  # noqa: F401

ANA, LUIS = str(uuid.uuid4()), str(uuid.uuid4())
NOON = datetime(2026, 12, 24, 11, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    now = SimpleNamespace(value=NOON)

    def tick():
        now.value += timedelta(microseconds=1)
        return now.value

    monkeypatch.setattr(alert_matcher, "_now", tick)
    return now


def matcher(session):
    return AlertMatcher(AlertRepository(session), NotificationRepository(session))


async def alert(world, user=ANA, **values):  # noqa: F811
    async with world.session() as s:
        s.add(Alert(user_id=user, name="Mi radar", keyword="chollo", **values))
        await s.commit()


async def new_deal(world, n, status="active"):  # noqa: F811
    async with world.session() as s:
        deal = Deal(title=f"Chollo {n}", slug=f"chollo-{n}", current_price=10, status=status, images=[],
                    affiliate_url="https://example.com/x")
        s.add(deal)
        await s.commit()
        return deal.id


async def announce(world, deal_id):  # noqa: F811
    async with world.session() as s:
        created = await matcher(s).notify_matching_alerts(await DealRepository(s).get_by_id(deal_id))
        await s.commit()
        return created


async def announce_new(world, *numbers):  # noqa: F811
    ids = [await new_deal(world, n) for n in numbers]
    for deal_id in ids:
        await announce(world, deal_id)
    return ids


async def inbox(world, user=ANA):  # noqa: F811
    """Lo que ve la persona, de más antiguo a más reciente."""
    async with world.session() as s:
        return list(reversed(await NotificationRepository(s).get_by_user(user)))


async def unread(world, user=ANA):  # noqa: F811
    async with world.session() as s:
        return await NotificationRepository(s).count_unread(user)


async def test_tres_sueltos_y_el_resto_en_un_agrupado(world, clock):  # noqa: F811
    await alert(world)
    for n in range(1, 4):
        await announce_new(world, n)
        clock.value += timedelta(minutes=15)
    assert [n.type for n in await inbox(world)] == ["alert_match"] * 3 and await unread(world) == 3

    await announce_new(world, 4)
    *_, group = seen = await inbox(world)
    assert len(seen) == 4 and await unread(world) == 4
    assert (group.type, group.title, group.body) == ("alert_group", "1 chollo más de tus alertas", "Último: Chollo 4")
    assert (group.link_url, group.deal_id) == (f"/notificaciones/{group.id}", None)

    await announce_new(world, 5, 6)
    *_, updated = seen = await inbox(world)
    assert len(seen) == 4 and await unread(world) == 4
    assert (updated.id, updated.title, updated.body) == (group.id, "3 chollos más de tus alertas", "Último: Chollo 6")


async def test_actualizar_uno_ya_leido_no_vuelve_a_molestar(world):  # noqa: F811
    await alert(world)
    await announce_new(world, 1, 2, 3, 4)
    async with world.session() as s:
        await NotificationRepository(s).mark_unread_as_read(ANA)
        await s.commit()
    await announce_new(world, 5)
    assert await unread(world) == 0
    assert "2 chollos más de tus alertas" in [n.title for n in await inbox(world)]


async def test_un_chollo_repetido_no_cuenta_otra_vez_ni_suelto_ni_agrupado(world, clock):  # noqa: F811
    await alert(world)
    await alert(world)
    ids = await announce_new(world, 1, 2, 3, 4)
    for later in (timedelta(hours=1), timedelta(days=1)):
        clock.value = NOON + later
        assert [await announce(world, deal_id) for deal_id in ids] == [0] * 4
    seen = await inbox(world)
    assert len(seen) == 4 and seen[-1].title == "1 chollo más de tus alertas"


@pytest.mark.parametrize("last, first", [
    (datetime(2026, 12, 24, 22, 59, 59, tzinfo=timezone.utc), datetime(2026, 12, 24, 23, 0, tzinfo=timezone.utc)),
    (datetime(2026, 7, 1, 21, 59, 59, tzinfo=timezone.utc), datetime(2026, 7, 1, 22, 0, tzinfo=timezone.utc)),
], ids=["invierno", "verano"])
async def test_el_dia_es_el_de_madrid(world, clock, last, first):  # noqa: F811
    await alert(world)
    clock.value = last
    await announce_new(world, 1, 2, 3, 4)
    clock.value = first
    await announce_new(world, 5, 6, 7, 8)
    assert [n.type for n in await inbox(world)].count("alert_group") == 2
    assert [n.type for n in await inbox(world)].count("alert_match") == 6


async def test_el_tope_es_de_cada_persona_y_solo_de_las_alertas(world):  # noqa: F811
    await alert(world)
    async with world.session() as s:
        for n in range(5):
            s.add(Notification(user_id=ANA, type="submission_approved", title=f"Propuesta {n}", created_at=NOON))
        await s.commit()
    await announce_new(world, 1, 2, 3)
    await alert(world, LUIS)
    await announce_new(world, 4)
    assert [n.type for n in await inbox(world)].count("alert_match") == 3
    assert [n.type for n in await inbox(world)].count("alert_group") == 1
    assert [n.type for n in await inbox(world, LUIS)] == ["alert_match"]


async def test_los_avisos_que_ya_habia_cuentan_y_no_se_tocan(world):  # noqa: F811
    await alert(world)
    ids = [await new_deal(world, n) for n in range(5)]
    async with world.session() as s:
        for n, deal_id in enumerate(ids):
            s.add(Notification(user_id=ANA, type="alert_match", title=f"Antiguo {n}", deal_id=deal_id, created_at=NOON))
        await s.commit()
    await announce_new(world, 9)
    seen = await inbox(world)
    assert sorted(n.title for n in seen) == ["1 chollo más de tus alertas", *(f"Antiguo {n}" for n in range(5))]
    assert all(not n.is_read for n in seen)


async def test_dos_procesos_a_la_vez_ni_dos_agrupados_ni_mas_de_tres(world):  # noqa: F811
    await alert(world)
    await alert(world, LUIS)
    ids = [await new_deal(world, n) for n in range(8)]
    await asyncio.gather(*(announce(world, deal_id) for deal_id in ids))
    for user in (ANA, LUIS):
        seen = await inbox(world, user)
        assert sorted(n.type for n in seen) == ["alert_group"] + ["alert_match"] * 3
        assert [n.title for n in seen if n.type == "alert_group"] == ["5 chollos más de tus alertas"]


async def test_un_error_de_la_base_al_avisar_no_deshace_lo_publicado_a_mano(world, monkeypatch):  # noqa: F811
    async def broken(self, rows):
        await self.db.execute(text("SELECT 1/0"))

    await alert(world)
    monkeypatch.setattr(NotificationRepository, "create_many", broken)
    async with world.session() as s:
        service = DealService(DealRepository(s), matcher(s), CatalogRepository(s))
        created = await service.create_deal({
            "title": "Chollo a mano", "slug": "a-mano", "current_price": 10, "previous_price": 20, "images": [],
            "discount_percentage": 50, "affiliate_url": "https://example.com/x", "status": "active",
        }, ANA)
        assert created.title == "Chollo a mano"  # se puede devolver al panel
        await s.commit()
    [deal] = await world.rows(Deal, slug="a-mano")
    assert deal.status == "active" and await inbox(world) == []


async def test_si_no_llega_el_turno_se_publica_igual(world, monkeypatch):  # noqa: F811
    await alert(world)
    deal_id = await new_deal(world, 1)
    monkeypatch.setattr(repository, "_NOTICE_LOCK_TIMEOUT", "200ms")
    async with world.session() as stuck, world.session() as s:
        await AlertRepository(stuck).lock_notices()
        deal = await DealRepository(s).get_by_id(deal_id)
        deal.current_price = 7
        assert await asyncio.wait_for(matcher(s).notify_matching_alerts(deal), 10) == 0
        await s.commit()
    [deal] = await world.rows(Deal)
    assert deal.current_price == 7 and await inbox(world) == []


async def test_el_limite_de_espera_solo_vale_para_el_turno(world):  # noqa: F811
    async with world.session() as s:
        before = await s.scalar(text("SHOW lock_timeout"))
        await AlertRepository(s).lock_notices()
        assert await s.scalar(text("SHOW lock_timeout")) == before


async def test_el_enlace_del_agrupado_ensena_sus_chollos_solo_a_su_duenyo(world):  # noqa: F811
    await alert(world)
    ids = await announce_new(world, 1, 2, 3, 4, 5, 6, 7, 8)
    async with world.session() as s:
        await s.execute(update(Deal).where(Deal.id == ids[4]).values(status="draft"))
        await s.execute(update(Deal).where(Deal.id == ids[5]).values(status="expired"))
        await s.execute(delete(Deal).where(Deal.id == ids[6]))
        await s.commit()
    group = next(n for n in await inbox(world) if n.type == "alert_group")

    async def db():
        async with world.session() as s:
            yield s

    async def seen_by(user, notification_id=group.id):
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=user)
        async with AsyncClient(transport=ASGITransport(app), base_url="http://test") as client:
            return await client.get(f"/v1/notifications/{notification_id}/deals")

    app.dependency_overrides[get_db] = db
    try:
        # El más reciente primero; ni borradores ni borrados.
        assert [d["slug"] for d in (await seen_by(ANA)).json()] == ["chollo-8", "chollo-6", "chollo-4"]
        assert (await seen_by(LUIS)).json() == []
        assert (await seen_by(ANA, "no-es-un-id")).status_code == 422
    finally:
        app.dependency_overrides.clear()
