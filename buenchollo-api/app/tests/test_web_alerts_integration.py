"""Avisos en la web de quien tiene una alerta que coincide, con lo programado y lo
automático, contra PostgreSQL real. Todos los usuarios son inventados."""

import asyncio
import uuid
from datetime import timedelta

import pytest

from app.core import events
from app.modules.alerts.application.alert_matcher import AlertMatcher
from app.modules.alerts.application.subscriber import on_deal_published
from app.modules.alerts.domain.models import Alert
from app.modules.alerts.infrastructure.repository import AlertRepository
from app.modules.deals.domain.models import Deal
from app.modules.deals.infrastructure.repository import DealRepository
from app.modules.notifications.domain.models import Notification
from app.modules.notifications.infrastructure.repository import NotificationRepository
from app.modules.scheduled_deals.application import publication_worker
from app.modules.scheduled_deals.domain.models import ScheduledDeal, ScheduledDealStatus
from app.tests.test_autopilot_flow_integration import ADMIN, MAIN, Crash, offer, pytestmark, world  # noqa: F401
from app.tests.test_telegram_no_repeat_integration import HIDDEN, SEEN, doubt, scene  # noqa: F401

ASIN = "B0TEST0001"
ANA, LUIS = str(uuid.uuid4()), str(uuid.uuid4())


@pytest.fixture(autouse=True)
def listening(world):  # noqa: F811
    events.subscribe(events.DealPublished, on_deal_published)


async def alert(world, user=ANA, **values):  # noqa: F811
    async with world.session() as s:
        s.add(Alert(user_id=user, name=values.pop("name", "Mi radar"), **values))
        await s.commit()


async def notified(world):  # noqa: F811
    return sorted(n.user_id for n in await world.rows(Notification))


async def due(world, *, price=70.0, channel=MAIN, **extra):  # noqa: F811
    """Una del dueño a 70 €, a punto de salir, con Amazon a `price`."""
    world.amazon.offers[ASIN] = offer(1, price=price)
    at = (world.now + timedelta(minutes=10 - world.now.minute % 5)).replace(second=0, microsecond=0)
    scheduled_id = await world.manual(ASIN, at, telegram_channel_id=channel, **extra)
    world.now = at + timedelta(seconds=1)
    return scheduled_id


async def test_una_programada_avisa_al_salir_y_no_antes(world):  # noqa: F811
    await alert(world, max_price=80)
    await due(world, price=72.0)
    assert await notified(world) == []  # programarla no avisa
    await world.publish(world.now - timedelta(minutes=4))
    assert await notified(world) == []  # ni la comprobación previa

    await world.publish()

    [notice] = await world.rows(Notification)
    [deal] = await world.rows(Deal)
    assert (notice.user_id, notice.deal_id, notice.link_url) == (ANA, deal.id, f"/chollo/{deal.slug}")
    assert deal.status == "active" and float(deal.current_price) == 72.0
    assert world.bot.notices == [] and world.alerts == []


async def test_una_automatica_avisa_al_salir(world):  # noqa: F811
    await alert(world, brand="sony")
    await world.mode("live")
    await world.seed_queue(offer(1))
    assert (await world.tick()).startswith("programado")
    assert await notified(world) == []
    await world.next_step()
    await world.publish()
    assert len(world.bot.to(MAIN)) == 1 and await notified(world) == [ANA]


async def test_una_automatica_que_no_sale_no_avisa(world):  # noqa: F811
    await alert(world, brand="sony")
    await world.mode("live")
    await world.seed_queue(offer(1))
    await world.tick()
    world.bot.ok = False
    await world.next_step()
    await world.publish()
    assert await notified(world) == []


async def test_en_modo_prueba_la_muestra_a_admin_no_avisa(world):  # noqa: F811
    await alert(world, brand="sony")
    await world.mode("test")
    await world.seed_queue(offer(1))
    await world.tick()
    assert len(world.bot.to(ADMIN)) == 1 and await notified(world) == []


async def test_una_programada_a_admin_no_avisa(world):  # noqa: F811
    await alert(world, max_price=80)
    await due(world, channel=ADMIN)
    await world.publish()
    assert len(world.bot.to(ADMIN)) == 1 and await notified(world) == []


async def test_se_respetan_las_preferencias_y_el_precio_real(world):  # noqa: F811
    """La alerta se compara con el precio al que sale, no con el que se programó."""
    await alert(world, max_price=71, name="hasta 71")
    await alert(world, LUIS, max_price=80, is_active=False)
    await alert(world, LUIS, max_price=80, notify_in_app=False)
    await due(world, price=72.0)
    await world.publish()
    assert len(world.bot.to(MAIN)) == 1 and await notified(world) == []


async def test_una_sola_vez_por_persona_aunque_tenga_dos_alertas_o_se_repita(world):  # noqa: F811
    for user, name in ((ANA, "a"), (ANA, "b"), (LUIS, "c")):
        await alert(world, user, max_price=80, name=name)
    await due(world)
    await world.publish()
    assert await notified(world) == sorted([ANA, LUIS])

    [deal] = await world.rows(Deal)
    world.now += timedelta(hours=1)
    await due(world, deal_id=deal.id)  # «Programar de nuevo»
    await world.publish()
    assert len(world.bot.to(MAIN)) == 2 and await notified(world) == sorted([ANA, LUIS])


async def test_un_chollo_que_ya_estaba_publicado_no_avisa_al_pasar_el_programador(world):  # noqa: F811
    """El despliegue: nada recorre lo que ya salió."""
    await due(world)
    await world.publish()
    await alert(world, max_price=80)
    for _ in range(3):
        await world.next_step(15)
        await world.publish()
    assert await notified(world) == []


async def test_dos_programadores_a_la_vez_avisan_una_vez(world):  # noqa: F811
    await alert(world, max_price=80)
    await due(world)
    await asyncio.gather(world.publish(), world.publish())
    assert len(world.bot.to(MAIN)) == 1 and await notified(world) == [ANA]


async def test_dos_procesos_que_avisan_del_mismo_chollo_a_la_vez(world):  # noqa: F811
    await due(world)
    await world.publish()
    await alert(world, max_price=80)
    [deal] = await world.rows(Deal)

    def matcher(session):
        return AlertMatcher(AlertRepository(session), NotificationRepository(session))

    async with world.session() as first, world.session() as second:
        assert await matcher(first).notify_matching_alerts(await DealRepository(first).get_by_id(deal.id)) == 1
        waiting = asyncio.create_task(
            matcher(second).notify_matching_alerts(await DealRepository(second).get_by_id(deal.id))
        )
        await asyncio.sleep(0.3)
        assert not waiting.done()
        await first.commit()
        assert await waiting == 0
        await second.commit()
    assert await notified(world) == [ANA]


async def test_un_fallo_con_las_alertas_ni_repite_ni_deshace_la_publicacion(world, monkeypatch):  # noqa: F811
    async def broken(self, rows):
        raise RuntimeError("it_fallo_simulado")

    await alert(world, max_price=80)
    scheduled_id = await due(world)
    monkeypatch.setattr(NotificationRepository, "create_many", broken)
    await world.publish()
    await world.publish()
    [row] = await world.rows(ScheduledDeal, id=scheduled_id)
    [deal] = await world.rows(Deal)
    assert (row.status, deal.status) == (ScheduledDealStatus.PUBLISHED, "active")
    assert len(world.bot.to(MAIN)) == 1 and len(world.published) == 1


@pytest.mark.parametrize("arrived", [SEEN, HIDDEN])
async def test_un_envio_en_duda_avisa_una_vez(scene, arrived):  # noqa: F811
    await alert(scene.world, max_price=80)
    await doubt(scene, "programada", "mensajero", arrived)
    for _ in range(3):
        await scene.pass_time(5)
        await scene.check()
        await scene.work()
    assert await notified(scene.world) == [ANA]


@pytest.mark.parametrize("origin", ["programada", "automática"])
async def test_si_el_proceso_cae_tras_enviar_se_avisa_al_cerrarla_y_con_su_precio(scene, monkeypatch, origin):  # noqa: F811
    async def crash(self, *args):
        raise Crash

    await alert(scene.world, max_price=80)
    with monkeypatch.context() as falling:
        falling.setattr(publication_worker.ScheduledPublicationWorker, "_record", crash)
        if origin == "programada":
            await scene.schedule()
            scene.world.amazon.offers[ASIN] = offer(1, price=74.0)
            await scene.work()
        else:
            await scene.start(origin)
    assert scene.messages == 1 and await notified(scene.world) == []
    for _ in range(3):
        await scene.pass_time(5)
        await scene.check()
        await scene.work()
    [deal] = await scene.world.rows(Deal)
    assert await notified(scene.world) == [ANA]
    assert (deal.status, float(deal.current_price)) == ("active", 74.0 if origin == "programada" else 70.0)
