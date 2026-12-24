"""De qué precio partía una programada, cuando la cierra otra pasada tras un fallo."""

from datetime import timedelta

import pytest
from sqlalchemy import update
from sqlalchemy.exc import OperationalError

from app.modules.deals.domain.models import Deal
from app.modules.scheduled_deals.application import publication_worker
from app.modules.scheduled_deals.domain.models import ScheduledDeal, ScheduledDealStatus
from app.modules.scheduled_deals.infrastructure.repository import ScheduledDealRepository
from app.tests.test_autopilot_flow_integration import MAIN, Crash, offer, pytestmark, world  # noqa: F401
from app.tests.test_web_alerts_integration import ASIN, due

Worker = publication_worker.ScheduledPublicationWorker


async def _raise(*args, **kwargs):
    raise OperationalError("x", {}, Exception("it_fallo_simulado"))


async def _crash(*args, **kwargs):
    raise Crash


async def _later(world, steps=4):  # noqa: F811
    for _ in range(steps):
        await world.next_step(15)
        await world.publish()


@pytest.mark.parametrize("crash", [True, False])
@pytest.mark.parametrize("price, on_file, summary, web", [
    (70.0, 60, "Mínimo histórico a 70 €", "Por menos de 71 €."),
    (76.0, 76, "Se queda en 76 €", "Ahorras 24 €. Buen sonido."),
])
async def test_si_falla_tras_enviar_la_ficha_se_cierra_igual_de_bien(
    world, monkeypatch, crash, price, on_file, summary, web,  # noqa: F811
):
    """La revisión diaria ya había cambiado el precio de la ficha."""
    same = price == 70.0
    await due(
        world, price=price, short_description=summary if same else "Se queda en 70 €",
        description_web=web if same else "Ahorras 30 €. Buen sonido.",
    )
    async with world.session() as s:
        await s.execute(update(Deal).values(current_price=on_file, discount_percentage=100 - on_file))
        await s.commit()
    with monkeypatch.context() as failing:
        if crash:
            failing.setattr(Worker, "_record", _crash)
        else:
            failing.setattr(Worker, "_mark_published", _raise)
            failing.setattr(ScheduledDealRepository, "lock_unconfirmed", _raise)
        try:
            await world.publish()
        except Crash:
            publication_worker._outcomes.clear()
    await _later(world)

    [scheduled], [deal] = await world.rows(ScheduledDeal), await world.rows(Deal)
    assert len(world.bot.to(MAIN)) == 1 and scheduled.claimed_at is not None
    assert (float(deal.current_price), deal.short_description, deal.description) == (price, summary, web)


async def test_si_no_llega_a_salir_el_limite_sigue_contando_desde_lo_programado(world, monkeypatch):  # noqa: F811
    async def busy(self, *args):
        raise publication_worker.TelegramPublicationInProgress()

    await due(world, price=76.0)
    with monkeypatch.context() as failing:
        failing.setattr(Worker, "_deliver", busy)
        failing.setattr(ScheduledDealRepository, "lock_unconfirmed", _raise)
        await world.publish()
    world.amazon.offers[ASIN] = offer(1, price=83.0)
    await _later(world)
    [scheduled] = await world.rows(ScheduledDeal)
    assert scheduled.status == ScheduledDealStatus.CANCELLED_PRICE and world.bot.to(MAIN) == []


async def test_al_pasarla_a_otra_tienda_no_vuelven_los_datos_de_antes(world, monkeypatch):  # noqa: F811
    async def busy(self, *args):
        raise publication_worker.TelegramPublicationInProgress()

    await due(world)
    monkeypatch.setattr(Worker, "_deliver", busy)
    await world.publish()
    other = {"asin": None, "affiliate_url": "https://www.coolmod.com/casco", "title": "Otro casco", "offer_price": 60}
    async with world.session() as s:
        await s.execute(update(ScheduledDeal).values(**other))
        await s.commit()
    world.now += timedelta(minutes=5)
    await world.publish()
    [scheduled] = await world.rows(ScheduledDeal)
    assert {name: getattr(scheduled, name) for name in other} == other and scheduled.auto_data is None


async def test_un_titulo_editado_al_ir_a_enviarla_no_se_pierde(world, monkeypatch):  # noqa: F811
    await due(world, price=76.0)
    real, done = ScheduledDealRepository.lock_schedule, []

    async def edited(self):
        if not done:
            done.append(True)
            async with world.session() as s:
                await s.execute(update(ScheduledDeal).values(title="Casco nuevo"))
                await s.commit()
        await real(self)

    monkeypatch.setattr(ScheduledDealRepository, "lock_schedule", edited)
    await world.publish()
    assert world.bot.to(MAIN) == []
    world.now += timedelta(minutes=5)
    await world.publish()
    [scheduled] = await world.rows(ScheduledDeal)
    assert (scheduled.status, scheduled.title) == (ScheduledDealStatus.PUBLISHED, "Casco nuevo")
