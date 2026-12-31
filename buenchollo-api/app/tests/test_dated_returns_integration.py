# ruff: noqa: F811
"""Los chollos que terminaron por fecha y vuelven a la web (ADR-036), contra PostgreSQL
real y con Amazon, IA y Telegram simulados. Los atrasados, sin alertas ni canales; los
demás, por la cola automática con un tope al día."""

import importlib.util
from datetime import timedelta
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import select, text, update

from app.modules.deal_autopilot.domain.models import AutopilotCandidate
from app.modules.deal_autopilot.domain.targets import TARGETS
from app.modules.deal_autopilot.infrastructure.repository import AutopilotRepository
from app.modules.deals.domain.models import Deal
from app.modules.deals.infrastructure.repository import DealRepository
from app.modules.scheduled_tasks.domain.models import ScheduledTask, ScheduledTaskRun, ScheduledTaskRunItem
from app.modules.telegram.domain.models import TelegramPublication
from app.tests.test_autopilot_flow_integration import MAIN, offer, pytestmark, world  # noqa: F401
from app.tests.test_autopilot_returns_integration import (
    ASIN,
    NETWORKS,
    candidate,
    ficha,
    forget,
    morning,
    published,
    review,
    send,
    set_deal,
    waiting,
)

_MIGRATION = Path(__file__).resolve().parents[2] / "alembic" / "versions" / "20261231180000_dated_returns.py"


def store_date(world, *, days_ago=1):
    """Las 23:59 de Madrid, como la rellena el editor con la fecha de Amazon."""
    return world.now.replace(hour=22, minute=59, second=0, microsecond=0) - timedelta(days=days_ago)


async def ended(world, n=1, *, days=12, backlog=False, **extra):
    """Publicado hace `days` días y terminado por la fecha que puso Amazon."""
    o = await published(world, n, days=days, **extra)
    await set_deal(world, o.asin, status="expired", offer_end_reason="expired_date", coupon_code="VIEJO",
                   expires_at=store_date(world), backlog_return=backlog)
    return o


async def several(world, count, *, backlog):
    """`count` terminados por fecha, publicados todos hace más de 10 días."""
    start, offers = world.now, []
    for n in range(1, count + 1):
        world.now = start + timedelta(minutes=30 * n)
        offers.append(await ended(world, n, title=f"Producto número {n} del dueño", previous=100.0 + n))
    if backlog:
        for o in offers:
            await set_deal(world, o.asin, backlog_return=True)
    return offers


async def nights(world, count, alerts):
    """Varias revisiones con sus turnos de publicación, sin búsquedas."""
    for _ in range(count):
        night = world.now
        await review(world, alerts=alerts)
        await morning(world)
        for _ in range(3):
            await send(world)
        world.now = night + timedelta(days=1)


async def nothing_sent(world, alerts, *, telegram):
    assert world.bot.posts == [] and world.bot.notices == [] and world.published == []
    alerts.assert_not_awaited()
    assert await world.count(TelegramPublication) == telegram
    return True


# ── Atrasados ────────────────────────────────────────────────────────────────

async def test_los_atrasados_vuelven_a_la_web_sin_alertas_ni_canales_ni_fecha_nueva(world):
    await world.mode("live")
    offers = await several(world, 3, backlog=True)
    before = {o.asin: await ficha(world, o.asin) for o in offers}
    telegram, networks = await world.count(TelegramPublication), [await world.count(m) for m in NETWORKS]
    alerts = AsyncMock()

    assert await review(world, alerts=alerts) == 0
    for asin, old in before.items():
        new = await ficha(world, asin)
        assert (new.status, new.offer_end_reason, new.backlog_return) == ("active", None, False)
        assert new.published_at == old.published_at
        # Sin fecha pasada, el limpiador no lo vuelve a caducar; el cupón era de aquella oferta.
        assert (new.expires_at, new.coupon_code) == (None, None)
    await nights(world, 15, alerts)

    assert await nothing_sent(world, alerts, telegram=telegram)
    assert await world.count(AutopilotCandidate) == 0
    assert [await world.count(m) for m in NETWORKS] == networks


async def test_si_la_primera_revision_se_corta_o_se_repite_tampoco_avisan(world):
    await world.mode("live")
    await several(world, 2, backlog=True)
    telegram, alerts = await world.count(TelegramPublication), AsyncMock()
    await review(world, cut=True)
    assert (await ficha(world)).status == "active"
    assert await review(world, alerts=alerts) == 0
    assert await review(world, alerts=alerts) == 0
    await nights(world, 3, alerts)
    assert await nothing_sent(world, alerts, telegram=telegram)


async def test_repartidos_en_varias_pasadas_siguen_siendo_atrasados(world, monkeypatch):
    """Amazon no contesta por uno la primera noche: conserva la marca y vuelve igual."""
    await world.mode("live")
    first, second = await several(world, 2, backlog=True)
    telegram, alerts = await world.count(TelegramPublication), AsyncMock()
    from app.tests import test_autopilot_returns_integration as returns

    whole = returns.Shop.get_product_previews
    monkeypatch.setattr(returns.Shop, "get_product_previews", lambda self, asins: {
        asin: product for asin, product in whole(self, asins).items() if asin != second.asin
    })
    await review(world, alerts=alerts)
    pending = await ficha(world, second.asin)
    assert ((await ficha(world, first.asin)).status, pending.status, pending.backlog_return) == ("active", "expired", True)

    monkeypatch.setattr(returns.Shop, "get_product_previews", whole)
    world.now += timedelta(days=1)
    await review(world, alerts=alerts)
    assert (await ficha(world, second.asin)).status == "active"
    await nights(world, 3, alerts)
    assert await nothing_sent(world, alerts, telegram=telegram)


async def test_sin_precio_de_amazon_sigue_siendo_atrasado(world):
    """Con stock pero sin precio no se ha podido decidir: la noche siguiente vuelve igual, sin avisos."""
    await world.mode("live")
    o = await ended(world, backlog=True)
    telegram, alerts = await world.count(TelegramPublication), AsyncMock()
    world.amazon.offers[ASIN] = offer(1, price=None)
    await review(world, alerts=alerts)
    pending = await ficha(world)
    assert (pending.status, pending.backlog_return) == ("expired", True)

    world.now += timedelta(days=1)
    world.amazon.offers[ASIN] = o
    await nights(world, 3, alerts)
    back = await ficha(world)
    assert (back.status, back.backlog_return) == ("active", False)
    assert await nothing_sent(world, alerts, telegram=telegram)


@pytest.mark.parametrize("gone", [offer(1, in_stock=False), offer(1, price=None, in_stock=False), None],
                         ids=["sin stock", "sin stock ni precio", "retirado"])
async def test_sin_stock_si_se_da_por_comprobado(world, gone):
    await world.mode("live")
    await ended(world, backlog=True)
    world.amazon.offers[ASIN] = gone
    await review(world)
    assert (await ficha(world)).backlog_return is False


async def test_un_atrasado_que_esperaba_en_la_cola_ya_no_sale(world):
    await world.mode("live")
    o = await ended(world)
    await review(world)
    assert await waiting(world) == 1
    # Termina otra vez antes de salir y pasa a ser un atrasado.
    world.now += timedelta(hours=1)
    await set_deal(world, status="expired", offer_end_reason="expired_date", backlog_return=True,
                   expires_at=store_date(world))
    telegram, alerts = await world.count(TelegramPublication), AsyncMock()
    await review(world, alerts=alerts)
    assert (await ficha(world, o.asin)).status == "active" and await waiting(world) == 0
    await nights(world, 4, alerts)
    assert await nothing_sent(world, alerts, telegram=telegram)


async def test_se_decide_con_el_precio_de_esa_revision_y_despues_sigue_el_camino_normal(world):
    await world.mode("live")
    o = await ended(world, backlog=True)
    world.amazon.offers[ASIN] = offer(1, price=90.0)
    alerts = AsyncMock()
    await review(world, alerts=alerts)
    old = await ficha(world)
    assert (old.status, old.backlog_return) == ("expired", False)

    world.now += timedelta(days=1)
    world.amazon.offers[ASIN] = o
    assert await review(world, alerts=alerts) == 1
    alerts.assert_awaited_once()
    assert (await ficha(world)).published_at == world.now


async def test_una_fecha_escrita_a_mano_se_respeta(world):
    await ended(world, backlog=True)
    await set_deal(world, expires_at=world.now - timedelta(hours=8))
    await review(world)
    assert (await ficha(world)).status == "expired"


async def test_el_atrasado_que_baja_de_verdad_despues_si_se_propone(world):
    await world.mode("live")
    await ended(world, backlog=True)
    await review(world)
    world.now += timedelta(days=1)
    world.amazon.offers[ASIN] = offer(1, price=60.0)
    assert await review(world) == 1
    assert await waiting(world) == 1


async def test_el_ranking_semanal_no_cuenta_los_que_vuelven_solo_a_la_web(world):
    o = await published(world, days=2)
    since = world.now - timedelta(days=7)
    await set_deal(world, first_published_at=world.now - timedelta(days=2), expires_at=None)
    async with world.session() as s:
        assert [d.external_id for d in await DealRepository(s).get_top_discount_active_since(since)] == [o.asin]
    await set_deal(world, web_only_since=world.now)
    async with world.session() as s:
        assert await DealRepository(s).get_top_discount_active_since(since) == []


# ── Tope diario ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize("limit, expected", [(5, 5), (2, 2), (0, 0)])
async def test_entran_los_mejores_hasta_el_tope_y_el_resto_no_se_acumula(world, limit, expected):
    assert world.settings.autopilot_dated_returns_per_day == 5
    world.settings.autopilot_dated_returns_per_day = limit
    await world.mode("live")
    offers = await several(world, 7, backlog=False)
    alerts = AsyncMock()

    assert await review(world, alerts=alerts) == expected
    assert alerts.await_count == 7                       # las alertas siguen su camino normal
    queued = {row.asin for row in await world.rows(AutopilotCandidate)}
    assert queued == {o.asin for o in offers[::-1][:expected]}  # más descuento cuanto mayor el número
    assert all([(await ficha(world, o.asin)).status == "active" for o in offers])

    for _ in range(12):
        world.now += timedelta(days=1)
        await review(world, alerts=alerts)
    assert {row.asin for row in await world.rows(AutopilotCandidate)} == queued
    assert alerts.await_count == 7


async def test_el_tope_es_por_dia_aunque_la_revision_se_repita(world):
    world.settings.autopilot_dated_returns_per_day = 2
    await world.mode("live")
    offers = await several(world, 4, backlog=False)
    for o in offers[2:]:
        await set_deal(world, o.asin, offer_end_reason="manual")
    assert await review(world) == 2
    for o in offers[2:]:
        await set_deal(world, o.asin, offer_end_reason="expired_date")
    world.now += timedelta(hours=1)
    assert await review(world) == 0


async def test_los_que_no_se_pueden_publicar_no_gastan_tope(world):
    world.settings.autopilot_dated_returns_per_day = 1
    await world.mode("live")
    await several(world, 2, backlog=False)
    # El mejor se publicó hace menos de 10 días.
    async with world.session() as s:
        best = await ficha(world, "B0TEST0002")
        await s.execute(update(TelegramPublication).where(TelegramPublication.deal_id == best.id)
                        .values(sent_at=world.now - timedelta(days=3)))
        await s.commit()
    assert await review(world) == 1
    assert (await candidate(world, ASIN)).status == "ready"


async def test_sale_una_vez_por_el_canal(world):
    await world.mode("live")
    await ended(world)
    await nights(world, 4, AsyncMock())
    assert len(world.published) == 1


# ── Automáticos: vuelven a los canales por la búsqueda ───────────────────────

async def auto_ended(world, *, days, reason="expired_date"):
    """Automático que salió por el canal hace `days` días y terminó."""
    await world.mode("live")
    await world.seed_queue(offer(1))
    await send(world)
    await world.tick()  # el paso de los 5 minutos siguientes da la reserva por publicada
    assert len(world.bot.to(MAIN)) == 1 and (await ficha(world)).source == "auto"
    world.now += timedelta(days=days) - timedelta(hours=7, minutes=31)
    forget(world)
    await set_deal(world, status="expired", offer_end_reason=reason,
                   expires_at=store_date(world) if reason == "expired_date" else None)


async def day_it_goes_out(world, limit=9):
    """Cada noche la revisión y, por la mañana, la búsqueda, que lo encuentra siempre. Devuelve qué día sale
    y comprueba que en los tres siguientes no se repite."""
    world.amazon.pages[TARGETS[0].key] = [world.amazon.offers[ASIN]]
    out = None
    for day in range(limit):
        night = world.now
        await review(world)
        await morning(world)
        for _ in range(3):
            async with world.session() as s:
                await AutopilotRepository(s).update_state(target_cursor=0)
                await s.commit()
            await world.discover()
            await send(world)
        if out is None and world.bot.to(MAIN):
            out = day
        if out is not None and day == out + 3:
            break
        world.now = night + timedelta(days=1)
    assert len(world.bot.to(MAIN)) == (out is not None)
    return out


@pytest.mark.parametrize("reason", ["expired_date", "price_increase"])
async def test_un_automatico_que_vuelve_sale_por_la_busqueda_ese_mismo_dia(world, reason):
    """La fecha nueva que le pone la revisión no es una publicación: no cuenta para los 7 días."""
    await auto_ended(world, days=12, reason=reason)
    assert await day_it_goes_out(world) == 0
    assert (await ficha(world)).status == "active"


async def test_un_automatico_publicado_hace_menos_de_siete_dias_no_se_repite(world):
    """Salió hace 3 días de verdad: vuelve a la web, pero al canal no hasta cumplir los 7."""
    await auto_ended(world, days=3)
    assert await day_it_goes_out(world) == 4


async def test_la_busqueda_no_adelanta_a_los_del_dueno_que_se_quedaron_sin_sitio(world):
    world.settings.autopilot_dated_returns_per_day = 0
    await world.mode("live")
    await ended(world)
    assert await day_it_goes_out(world, limit=6) is None


# ── Migración ────────────────────────────────────────────────────────────────

def run(sync_conn, step):
    spec = importlib.util.spec_from_file_location("dated_returns_migration", _MIGRATION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with Operations.context(MigrationContext.configure(sync_conn)):
        getattr(module, step)()


async def test_la_migracion_marca_solo_los_ya_terminados_con_la_fecha_pasada(world):
    past, future = "now() - interval '1 day'", "now() + interval '1 day'"
    rows = [("a", "expired", past), ("b", "active", past), ("c", "expired", future), ("d", "expired", "NULL")]
    async with world.engine.begin() as conn:
        await conn.run_sync(run, "downgrade")
        for slug, status, expires_at in rows:
            await conn.execute(text(
                "INSERT INTO deals (id, title, slug, current_price, affiliate_url, status, source, images, temperature, "
                "votes_up, votes_down, click_count, comment_count, favorite_count, show_keepa_chart, expires_at) VALUES "
                f"(gen_random_uuid(), 'x', '{slug}', 1, 'u', '{status}', 'manual', '[]', 0, 0, 0, 0, 0, 0, false, {expires_at})"
            ))
        await conn.run_sync(run, "upgrade")
    marked = {deal.slug: (deal.backlog_return, deal.web_only_since) for deal in await world.rows(Deal)}
    assert marked == {"a": (True, None), "b": (False, None), "c": (False, None), "d": (False, None)}


async def test_volver_atras_deja_el_historial_como_lo_entiende_la_version_anterior(world):
    """La API anterior rechaza `returned_to_web`: el historial del panel daría un 500."""
    items = [
        ScheduledTaskRunItem(
            deal_id_snapshot="x", title="x", slug="x", external_id=ASIN, affiliate_url="u", old_price=1,
            reason="deal_again", transition=transition,
        ) for transition in ("returned_to_web", "offer_ended")
    ]
    async with world.session() as s:
        task = await s.scalar(select(ScheduledTask).where(ScheduledTask.task_type == "price_check"))
        if task is None:
            s.add(task := ScheduledTask(task_type="price_check"))
            await s.flush()
        done = ScheduledTaskRun(task_id=task.id, trigger_type="scheduled", status="completed", started_at=world.now)
        done.items = items
        s.add(done)
        await s.commit()
    async with world.engine.begin() as conn:
        await conn.run_sync(run, "downgrade")
        await conn.run_sync(run, "upgrade")
    found = [item.transition for item in await world.rows(ScheduledTaskRunItem, run_id=done.id)]
    assert sorted(found) == ["offer_ended", "reactivated"]
