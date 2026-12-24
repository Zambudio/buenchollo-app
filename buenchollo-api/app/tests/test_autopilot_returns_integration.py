# ruff: noqa: F811
"""Los chollos que vuelven, de la revisión diaria a la publicación (ADR-033), contra
PostgreSQL real y con Amazon, IA y Telegram simulados."""

import asyncio
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import func, inspect, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import events
from app.modules.catalog.application.reactivation_notifier import ReactivationNotifier, notifiable_events
from app.modules.catalog.domain.models import PriceHistory
from app.modules.catalog.infrastructure.repository import CatalogRepository
from app.modules.categories.domain.models import Category
from app.modules.comments.domain.models import DealComment
from app.modules.deal_autopilot.application.discover import candidate_values
from app.modules.deal_autopilot.application.returns import ReturnedDeals
from app.modules.deal_autopilot.domain.models import AutopilotCandidate, AutopilotProduct
from app.modules.deal_autopilot.domain.targets import TARGETS
from app.modules.deal_autopilot.infrastructure.repository import AutopilotRepository
from app.modules.deals.domain.models import Deal, DealVote
from app.modules.deals.infrastructure.repository import DealRepository
from app.modules.facebook.application.queue import queue_facebook_post
from app.modules.facebook.domain.models import FacebookPost
from app.modules.instagram.application.queue import queue_instagram_post
from app.modules.instagram.domain.models import InstagramPost
from app.modules.products.domain.entities import ProductPreview
from app.modules.scheduled_deals.domain.models import ScheduledDeal, ScheduledDealStatus
from app.modules.scheduled_tasks.application.price_check_handler import PriceCheckHandler
from app.modules.telegram.application import deal_photo
from app.modules.telegram.application.main_channel import MainChannelPublisher
from app.modules.telegram.domain.models import TelegramPublication, TelegramRelay
from app.modules.telegram.infrastructure.relay_repository import TelegramRelayRepository
from app.modules.whatsapp.application.queue import queue_whatsapp_post
from app.modules.whatsapp.domain.models import WhatsAppPost
from app.tests.test_autopilot_flow_integration import (  # noqa: F401
    ADMIN, AUTHOR, MAIN, offer, pytestmark, world,
)

ASIN = "B0TEST0001"
TITLE = "Auriculares del dueño X100"
NOTHING = "sin chollos que cumplan los filtros"
NONE_LEFT = "ninguno sigue siendo buena oferta"
NETWORKS = (FacebookPost, InstagramPost, WhatsAppPost)


class Shop:
    """La vía a Amazon de la revisión diaria."""

    def __init__(self, world):
        self.world = world

    def get_product_previews(self, asins):
        found = {}
        for asin in asins:
            o = self.world.amazon.offers.get(asin)
            found[asin] = o and ProductPreview(
                asin=asin, current_price=o.price, original_price=o.previous_price, in_stock=o.in_stock,
                discount_percentage=round(o.discount) if o.discount else None, seller_id=o.seller_id,
                reference_basis=o.basis_type)
        return found


async def review(world, *, alerts=None, cut=False):
    """La revisión de precios y lo que hace después con lo que vuelve. `cut`: el proceso
    se cae justo entre las dos cosas."""
    async with world.session() as s:
        handler = PriceCheckHandler(Shop(world), CatalogRepository(s), sleep=lambda _: None)
        applied = await handler.apply(await handler.collect(), {"price_tolerance_percent": 5}, world.now)
        await s.commit()
        if cut:
            return None
        run = SimpleNamespace(items=[
            SimpleNamespace(transition=c.transition, deal_id_snapshot=c.deal_id, old_price=c.old_price) for c in applied
        ])
        notifier = ReactivationNotifier(
            SimpleNamespace(notify_matching_alerts=alerts or AsyncMock()), DealRepository(s),
            ReturnedDeals(AutopilotRepository(s), world.settings),
        )
        queued = await notifier.notify(notifiable_events(run), world.now)
        await s.commit()
    return queued


async def ficha(world, asin=ASIN):
    [deal] = await world.rows(Deal, external_id=asin)
    return deal


async def candidate(world, asin=ASIN):
    [found] = await world.rows(AutopilotCandidate, asin=asin)
    return found


async def set_deal(world, asin=ASIN, **values):
    async with world.session() as s:
        await s.execute(update(Deal).where(Deal.external_id == asin).values(**values))
        await s.commit()


async def published(world, n=1, *, days=12, **extra):
    """Un chollo del dueño que salió hace `days` días. El reloj queda a las 2:34 de la
    noche en que lo mira la revisión."""
    o = offer(n, **{key: extra.pop(key) for key in ("brand", "parent", "price", "previous") if key in extra})
    world.amazon.offers[o.asin] = o
    fields = {"title": TITLE, "short_description": "Resumen del dueño", "description_web": "Ficha del dueño",
              "slug": f"ficha-{n}", "brand": o.brand, "offer_price": o.price, "regular_price": o.previous_price,
              "image_url": "https://m.media-amazon.com/del-dueno.jpg", **extra}
    await world.manual(o.asin, world.now + timedelta(minutes=4), **fields)
    world.now += timedelta(minutes=4)
    await world.publish()
    world.now += timedelta(days=days) - timedelta(hours=7, minutes=31)
    forget(world)
    return o


def forget(world):
    world.bot.posts.clear()
    world.bot.notices.clear()
    world.published.clear()
    world.amazon.calls.clear()


async def goes_away_and_returns(world, n=1, *, days=12, back=None, **extra):
    """Sale, sube de precio y vuelve `days` días después de publicarse."""
    o = await published(world, n, days=days - 1, **extra)
    world.amazon.offers[o.asin] = offer(n, price=o.previous_price * 0.97, previous=o.previous_price, brand=o.brand)
    await review(world)
    assert (await ficha(world, o.asin)).status == "expired"
    world.now += timedelta(days=1)
    world.amazon.offers[o.asin] = back or o
    forget(world)
    return o


async def not_sent(world, how, *, days=12):
    """Programado del dueño que no salió; vuelve a su precio `days` días después."""
    o = offer(1)
    world.amazon.offers[ASIN] = o
    await world.manual(ASIN, world.now + timedelta(minutes=4), title=TITLE, slug="ficha-1")
    world.now += timedelta(minutes=4)
    world.amazon.offers[ASIN] = {
        "precio": offer(1, price=90.0), "stock": offer(1, in_stock=False), "minimo": offer(1, price=75.0, previous=80.0),
    }[how]
    if how == "minimo":
        async with world.session() as s:
            await s.execute(update(ScheduledDeal).values(regular_price=80))
            await s.commit()
    await world.publish()
    [row] = await world.rows(ScheduledDeal)
    assert row.status in (ScheduledDealStatus.CANCELLED_PRICE, ScheduledDealStatus.CANCELLED_STOCK)
    assert len(world.bot.notices) == 1 and world.bot.posts == []       # el aviso de fallo se conserva
    world.now += timedelta(days=days) - timedelta(hours=7, minutes=31)
    forget(world)
    return o


async def morning(world):
    """De la revisión (2:34) a la primera hora de publicar que se mira en las pruebas."""
    world.now += timedelta(hours=7, minutes=27)


async def send(world):
    """Prepara y publica. Devuelve lo que dijo al preparar."""
    result = await world.tick()
    await world.next_step()
    await world.publish()
    await world.next_step(1)
    return result


async def one_day(world, *, turns=3):
    """De una revisión a la siguiente, con varios turnos de publicación por la mañana."""
    night = world.now
    await review(world)
    await morning(world)
    for _ in range(turns):
        await world.discover()
        await send(world)
    world.now = night + timedelta(days=1)


async def days_until_out(world, limit=15):
    """Qué día sale (0: el primero) y que en los tres siguientes no se repite."""
    for day in range(limit):
        await one_day(world)
        if world.bot.to(MAIN):
            for _ in range(3):
                await one_day(world)
            assert len(world.bot.to(MAIN)) == 1
            return day
    return None


async def waiting(world):
    async with world.session() as s:
        return await AutopilotRepository(s).queue_size(world.now)


def silent_admin(world):
    return world.bot.to(ADMIN) == [] and world.bot.notices == [] and world.alerts == []


# ── Los dos casos ────────────────────────────────────────────────────────────

@pytest.mark.parametrize("how", ["vuelve", "baja"])
async def test_un_publicado_que_vuelve_a_bajar_sale_una_vez_y_actualiza_su_ficha(world, how):
    await world.mode("live")
    if how == "vuelve":
        await goes_away_and_returns(world)
    else:
        await published(world)
        world.amazon.offers[ASIN] = offer(1, price=60.0)
    old = await ficha(world)
    async with world.session() as s:
        s.add(DealVote(deal_id=old.id, user_id=AUTHOR, vote=1))
        s.add(DealComment(deal_id=old.id, user_id=AUTHOR, content="Muy buenos"))
        await s.execute(update(Deal).values(votes_up=1, temperature=1, comment_count=1))
        await s.commit()

    assert await review(world) == 1
    assert silent_admin(world) and world.bot.posts == []
    await morning(world)
    assert (await send(world)).startswith(f"programado {ASIN}")

    [caption] = world.bot.to(MAIN)
    assert TITLE in caption and "Suena de maravilla" in caption and "Ver en Amazon" in caption
    assert silent_admin(world)
    [event] = world.published
    assert event.automatic and event.channel_id == MAIN and "tag=nuestro-21" in event.text
    new = await ficha(world)
    assert (new.id, new.slug, new.created_at, new.source) == (old.id, old.slug, old.created_at, "manual")
    assert (new.votes_up, new.temperature, new.comment_count) == (1, 1, 1)
    assert await world.count(DealVote) == await world.count(DealComment) == 1
    price = 70.0 if how == "vuelve" else 60.0
    assert (new.status, float(new.current_price), new.discount_percentage) == ("active", price, 100 - int(price))
    assert new.published_at > old.published_at and world.now - new.published_at < timedelta(minutes=5)
    # Lo que escribió el dueño sigue en la ficha.
    assert (new.title, new.short_description, new.description) == (TITLE, "Resumen del dueño", "Ficha del dueño")
    assert new.image_url == "https://m.media-amazon.com/del-dueno.jpg"
    assert new.price_reference_type == "amazon_list_price"

    # Ni otra revisión ni más turnos lo repiten.
    for _ in range(3):
        await review(world)
        world.now += timedelta(hours=1)
        await world.discover()
        await send(world)
    assert len(world.bot.to(MAIN)) == 1 and await world.count(Deal) == 1 and silent_admin(world)


@pytest.mark.parametrize("how", ["precio", "stock", "minimo"])
@pytest.mark.parametrize("days", [2, 12])
async def test_un_programado_que_no_salio_se_publica_cuando_vuelve_a_su_precio(world, how, days):
    await world.mode("live")
    o = await not_sent(world, how, days=days)
    before = await ficha(world)
    if how == "minimo":
        assert (before.status, before.parked_reason) == ("draft", "low_discount")
    world.amazon.offers[ASIN] = o
    assert await review(world) == 1
    assert ((await candidate(world)).origin, (await candidate(world)).last_published_at) == ("unsent", None)
    await morning(world)
    assert (await send(world)).startswith("programado")
    assert len(world.bot.to(MAIN)) == 1 and silent_admin(world)
    after = await ficha(world)
    assert (after.id, after.slug, after.status, after.parked_reason) == (before.id, "ficha-1", "active", None)
    assert await world.count(Deal) == await world.count(ScheduledDeal) == 1


async def test_si_antes_paso_por_la_web_sin_oferta_tambien_es_uno_que_no_salio(world):
    """El camino más habitual: subió, la revisión lo dejó «Sin oferta» y vuelve días después."""
    await world.mode("live")
    o = await not_sent(world, "precio", days=1)
    assert await review(world) == 0
    assert (await ficha(world)).status == "expired" and world.bot.notices == []
    world.now += timedelta(days=2)
    world.amazon.offers[ASIN] = o
    assert await review(world) == 1
    assert (await candidate(world)).origin == "unsent"


async def test_el_que_no_llego_al_minimo_sigue_en_borrador_hasta_que_llegue(world):
    await world.mode("live")
    await not_sent(world, "minimo", days=1)
    for _ in range(2):
        assert await review(world) == 0
        assert ((await ficha(world)).status, await world.count(AutopilotCandidate)) == ("draft", 0)
        world.now += timedelta(days=1)


# ── Se comprueba otra vez en Amazon ──────────────────────────────────────────

LAST_MINUTE = {
    "sin_stock": dict(in_stock=False), "descuento_bajo": dict(price=71.0, previous=78.0),
    "descuento_excesivo": dict(price=45.0), "precio_ha_subido": dict(price=79.0),
}


@pytest.mark.parametrize("when", ["preparar", "publicar"])
@pytest.mark.parametrize("reason", [*LAST_MINUTE, "no_disponible"])
async def test_si_ya_no_cumple_no_sale(world, when, reason):
    await world.mode("live")
    await goes_away_and_returns(world)
    await review(world)
    await morning(world)
    if when == "publicar":
        assert (await world.tick()).startswith("programado")
    if reason == "no_disponible":
        del world.amazon.offers[ASIN]
    else:
        world.amazon.offers[ASIN] = offer(1, **LAST_MINUTE[reason])
    before = await ficha(world)
    if when == "preparar":
        assert await send(world) == NONE_LEFT
    else:
        await world.next_step()
        await world.publish()
    assert world.bot.posts == [] and silent_admin(world) and world.published == []
    left = await candidate(world)
    assert left.status == "discarded"
    assert left.discard_reason == ("sin_stock" if (when, reason) == ("publicar", "no_disponible") else reason)
    after = await ficha(world)
    assert (after.published_at, after.current_price) == (before.published_at, before.current_price)


@pytest.mark.parametrize("change,reason", [
    (dict(condition="Used"), "no_nuevo"), (dict(seller_id=None), "cambio_de_vendedor"),
])
async def test_ni_usado_ni_de_vendedor_desconocido(world, change, reason):
    await world.mode("live")
    await goes_away_and_returns(world)
    await review(world)
    await morning(world)
    world.amazon.offers[ASIN] = offer(1, **change)
    assert await send(world) == NONE_LEFT
    assert (await candidate(world)).discard_reason == reason and world.bot.posts == []


async def test_un_inflado_no_entra_y_si_ya_estaba_no_sale(world):
    await world.mode("live")
    await goes_away_and_returns(world)
    old = {"first_seen_on": (world.now - timedelta(days=20)).date(), "last_seen_on": world.now.date(),
           "seen_days": 5, "min_price": 70, "max_price": 72, "sum_price": 355}
    async with world.session() as s:
        await s.execute(PriceHistory.__table__.delete())
        s.add(AutopilotProduct(asin=ASIN, **old))
        await s.commit()
    assert await review(world) == 0 and await world.count(AutopilotCandidate) == 0

    async with world.session() as s:                        # ya estaba en cola
        await s.execute(update(AutopilotProduct).values(max_price=100))
        await s.commit()
    await set_deal(world, status="expired", offer_end_reason="price_increase")
    assert await review(world) == 1
    async with world.session() as s:
        await s.execute(update(AutopilotProduct).values(max_price=72))
        await s.commit()
    await morning(world)
    assert await send(world) == NONE_LEFT
    assert (await candidate(world)).discard_reason == "referencia_inflada" and world.bot.posts == []


@pytest.mark.parametrize("price,previous,enters", [
    (90.0, 100.0, True), (90.5, 100.0, True), (90.6, 100.0, False),   # el 10 % que se enseña, como en lo manual
    (360.0, 400.0, True), (50.0, 100.0, True), (49.0, 100.0, False),
    (9.99, 19.98, True),                                             # sin precio mínimo: ya lo eligió el dueño
])
async def test_del_10_al_50_por_ciento(world, price, previous, enters):
    await world.mode("live")
    await published(world, price=price, previous=previous, discount_percentage=30) if enters else await published(world)
    await set_deal(world, status="expired", offer_end_reason="out_of_stock", offer_price=price)
    world.amazon.offers[ASIN] = offer(1, price=price, previous=previous)
    assert await review(world) == int(enters)
    await morning(world)
    result = await send(world)
    assert result.startswith("programado") if enters else result == NOTHING
    assert len(world.bot.to(MAIN)) == int(enters)


async def test_los_demas_automaticos_conservan_su_minimo(world):
    await world.mode("live")
    await world.seed_queue(offer(1, price=85.0), offer(2, price=340.0, previous=390.0))
    assert await world.tick() == NOTHING and await world.count(AutopilotCandidate) == 0


async def test_no_se_les_pide_marca_ni_tipo_de_producto(world):
    await world.mode("live")
    await goes_away_and_returns(world, brand="NADIE", title="Funda compatible con teléfono Zeta 9")
    assert await review(world) == 1
    await morning(world)
    assert (await send(world)).startswith("programado") and len(world.bot.to(MAIN)) == 1


# ── Sin repetir ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize("days,enters", [(4, False), (9, False), (11, True)])
async def test_el_plazo_de_la_revision_manda_sobre_el_de_la_cola(world, days, enters):
    await world.mode("live")
    await published(world, days=days)
    world.amazon.offers[ASIN] = offer(1, price=60.0)
    assert await review(world) == int(enters)
    assert await world.count(AutopilotCandidate) == int(enters)


async def test_si_la_cola_pide_mas_dias_mandan_los_suyos(world):
    world.settings.autopilot_repeat_days = 15
    await world.mode("live")
    await published(world, days=12)
    world.amazon.offers[ASIN] = offer(1, price=60.0)
    assert await review(world) == 0


async def test_solo_en_la_web_cuenta_desde_que_se_puso(world):
    await world.mode("live")
    await published(world)
    async with world.session() as s:
        await s.execute(TelegramPublication.__table__.delete())
        await s.execute(ScheduledDeal.__table__.delete())
        await s.commit()
    await set_deal(world, published_at=world.now - timedelta(days=3))     # la relanzó el dueño en la web
    world.amazon.offers[ASIN] = offer(1, price=60.0)
    assert await review(world) == 0
    await set_deal(world, published_at=world.now - timedelta(days=30))
    assert await review(world) == 1
    assert (await candidate(world)).origin == "returned"


async def test_un_aviso_antiguo_a_admin_cuenta_como_publicado(world):
    """El dueño los reenviaba a mano al canal principal y aquí no nos enterábamos."""
    await world.mode("live")
    await published(world)
    await set_deal(world, admin_notified_at=world.now - timedelta(days=5), admin_notified_price=66)
    world.amazon.offers[ASIN] = offer(1, price=60.0)
    assert await review(world) == 0
    world.now += timedelta(days=5)
    assert await review(world) == 1


@pytest.mark.parametrize("which", ["el mismo", "una variante"])
@pytest.mark.parametrize("when", ["antes", "despues"])
async def test_si_el_dueno_lo_tiene_programado_no_sale(world, which, when):
    await world.mode("live")
    await goes_away_and_returns(world)
    at = world.now + timedelta(days=3, minutes=1)
    asin, title = (ASIN, TITLE) if which == "el mismo" else ("B0MANUAL01", f"{TITLE} Negro")

    async def program():
        reuse = {"deal_id": (await ficha(world)).id} if which == "el mismo" else {}
        await world.manual(asin, at, title=title, **reuse)
    if when == "antes":
        await program()
        await review(world)
    else:
        assert await review(world) == 1
        await program()
    await morning(world)
    assert await send(world) == NOTHING
    assert world.bot.posts == []
    [row] = await world.rows(ScheduledDeal, status=ScheduledDealStatus.SCHEDULED)
    assert (row.origin, row.scheduled_at, row.asin) == ("manual", at.replace(second=0), asin)


async def test_si_el_dueno_lo_programa_con_la_automatica_ya_reservada_manda_lo_suyo(world):
    await world.mode("live")
    await goes_away_and_returns(world)
    await review(world)
    await morning(world)
    assert (await world.tick()).startswith("programado")
    await world.manual(ASIN, world.now + timedelta(days=2, minutes=4), title=TITLE, deal_id=(await ficha(world)).id)
    await world.next_step()
    await world.publish()
    assert world.bot.posts == []
    [row] = await world.rows(ScheduledDeal)
    assert (row.origin, row.status) == ("manual", ScheduledDealStatus.SCHEDULED)


async def test_otra_talla_o_color_publicada_hace_menos_de_10_dias_tambien_cuenta(world):
    await world.mode("live")
    await goes_away_and_returns(world, days=3)
    await set_deal(world, slug="ficha-vieja")
    async with world.session() as s:                         # la suya salió hace 20 días
        for table, column in ((TelegramPublication, "sent_at"), (ScheduledDeal, "scheduled_at")):
            await s.execute(update(table).values({column: world.now - timedelta(days=20)}))
        await s.commit()
    twin = offer(2)
    world.amazon.offers[twin.asin] = twin
    await world.manual(twin.asin, world.now + timedelta(minutes=6), title=f"{TITLE} Azul")
    world.now += timedelta(minutes=6)
    await world.publish()
    world.now += timedelta(days=8)
    forget(world)
    assert await review(world) == 1
    await morning(world)
    assert await send(world) == NOTHING and world.bot.posts == []


async def test_si_ya_estaba_en_cola_hay_una_sola_fila_y_sale_una_vez(world):
    await world.mode("live")
    await goes_away_and_returns(world)
    async with world.session() as s:
        await AutopilotRepository(s).upsert_candidate(candidate_values(offer(1), TARGETS[0], "audio", 50), world.now)
        await s.commit()
    assert await review(world) == 1
    assert (await candidate(world)).origin == "returned"
    await morning(world)
    await send(world)
    world.now += timedelta(hours=2)
    await send(world)
    assert len(world.bot.to(MAIN)) == 1


async def test_dos_revisiones_y_dos_preparadores_a_la_vez_dan_un_envio(world):
    await world.mode("live")
    await goes_away_and_returns(world)
    assert await review(world) == 1
    await review(world)                                       # «Ejecutar ahora» el mismo día
    assert await world.count(AutopilotCandidate) == 1
    await morning(world)
    results = await asyncio.gather(world.tick(), world.tick())
    assert sum(r.startswith("programado") for r in results) == 1
    await world.next_step()
    await asyncio.gather(world.publish(), world.publish())
    assert len(world.bot.to(MAIN)) == 1 and await world.count(ScheduledDeal) == 1


async def test_si_el_dueno_corrige_el_precio_por_la_manana_sale_igual(world):
    """Esa edición cambia el histórico del día, y la fecha que puso la revisión no puede
    pasar por una publicación del dueño."""
    await world.mode("live")
    await goes_away_and_returns(world)
    await review(world)
    async with world.session() as s:
        await world.deals(s).update_deal((await ficha(world)).id, {"current_price": 69})
        await s.commit()
    await morning(world)
    assert (await send(world)).startswith("programado")


async def test_telegram_caido_se_reintenta_y_sale_una_vez(world):
    await world.mode("live")
    await goes_away_and_returns(world)
    await review(world)
    before = await ficha(world)
    await morning(world)
    world.bot.ok = False
    await send(world)
    waiting = await candidate(world)
    assert (waiting.status, waiting.origin, waiting.attempts) == ("ready", "returned", 1)
    after = await ficha(world)
    assert (after.id, after.published_at, after.title) == (before.id, before.published_at, TITLE)
    world.bot.ok = True
    for _ in range(12):
        await world.discover()  # la búsqueda periódica hace que se vuelva a mirar la cola
        await send(world)
    assert len(world.bot.to(MAIN)) == 1 and await world.count(Deal) == 1


async def test_en_cada_red_sale_una_vez_aunque_la_ficha_ya_tuviera_publicaciones(world):
    s = world.settings
    s.instagram_enabled = s.whatsapp_enabled = True
    s.facebook_channels = s.instagram_channels = s.whatsapp_channels = "main,admin"

    async def networks(e):
        common = dict(deal_id=e.deal_id, telegram_text=e.text, card=e.card, image_url=e.image_url,
                      automatic=e.automatic, now=world.now)
        await queue_facebook_post(e.session, s, **common)
        await queue_instagram_post(e.session, s, **common)
        await queue_whatsapp_post(e.session, s, whatsapp_text=e.whatsapp_text, **common)
    events.subscribe(events.DealPostPublished, networks)
    await world.mode("live")
    await goes_away_and_returns(world)
    assert [await world.count(model) for model in NETWORKS] == [1, 1, 1]
    await review(world)
    await morning(world)
    for _ in range(4):
        await send(world)
    assert len(world.bot.to(MAIN)) == 1
    deal = await ficha(world)
    for model in NETWORKS:
        posts = await world.rows(model)
        assert len(posts) == 2 and {str(p.deal_id) for p in posts} == {deal.id}
    assert len(await world.rows(TelegramPublication, channel_kind="main")) == 1


# ── La cola ──────────────────────────────────────────────────────────────────

async def test_la_busqueda_ni_lo_descarta_ni_lo_pisa(world):
    await world.mode("live")
    await goes_away_and_returns(world)
    await review(world)
    before = await candidate(world)
    for found in (offer(1), offer(1, brand="NADIE"), offer(1, price=85.0)):
        world.amazon.pages = {t.key: [found] for t in TARGETS}
        await world.discover()
        now = await candidate(world)
        assert (now.status, now.origin, now.deal_id, now.score) == ("ready", "returned", before.deal_id, before.score)


async def test_uno_que_caduco_vuelve_a_ser_de_la_busqueda(world):
    await world.mode("live")
    await goes_away_and_returns(world)
    await review(world)
    world.now += timedelta(days=9)
    async with world.session() as s:
        await AutopilotRepository(s).upsert_candidate(candidate_values(offer(1), TARGETS[0], "audio", 50), world.now)
        await s.commit()
    found = await candidate(world)
    assert (found.origin, found.status, found.score) == ("search", "ready", 50)


async def test_con_la_cola_llena_sale_de_los_primeros(world):
    """Un 10 % puntúa muy por debajo de los demás: sin ayuda caducaría esperando."""
    await world.mode("live")
    await goes_away_and_returns(world, price=88.0)
    await review(world)
    await morning(world)
    await world.seed_queue(*(offer(n, price=65.0, brand="Creative") for n in range(2, 26)))
    for _ in range(12):
        await world.tick()
        world.now += timedelta(minutes=4)
        await world.publish()
        world.now += timedelta(minutes=1)
    assert any(TITLE in caption for caption in world.bot.to(MAIN))


async def test_no_van_dos_seguidos_del_mismo_tipo(world):
    await world.mode("live")
    async with world.session() as s:
        subs = dict((await s.execute(select(Category.slug, Category.id))).tuples().all())
    monitor, keyboard = str(subs["monitores"]), str(subs["teclados"])
    for n, (brand, sub) in enumerate((("LG", monitor), ("AOC", monitor), ("Cherry", keyboard)), 1):
        world.amazon.offers[f"B0TEST000{n}"] = offer(n, brand=brand)
        await world.manual(f"B0TEST000{n}", world.now + timedelta(minutes=4), title=f"Modelo {brand} Z{n}00 Pro",
                           brand=brand, subcategory_id=sub)
        world.now += timedelta(minutes=5)
        await world.publish()
    world.now += timedelta(days=12) - timedelta(hours=8)
    for n, price in ((1, 55.0), (2, 56.0), (3, 60.0)):
        world.amazon.offers[f"B0TEST000{n}"] = offer(n, price=price)
    forget(world)
    assert await review(world) == 3
    world.now += timedelta(hours=8)
    for _ in range(3):
        await send(world)
        world.now += timedelta(hours=1)
    brands = [next(b for b in ("LG", "AOC", "Cherry") if b in caption) for caption in world.bot.to(MAIN)]
    assert brands[1] == "Cherry" and sorted(brands) == ["AOC", "Cherry", "LG"]


async def test_lo_que_publico_solo_el_sistema_no_entra_por_aqui(world):
    await world.mode("live")
    await goes_away_and_returns(world)
    await set_deal(world, source="auto")
    assert await review(world) == 0 and await world.count(AutopilotCandidate) == 0
    assert silent_admin(world)


@pytest.mark.parametrize("change", ["terminado", "borrado"])
@pytest.mark.parametrize("when", ["en cola", "reservado"])
async def test_si_el_dueno_lo_termina_o_lo_borra_no_sale(world, change, when):
    await world.mode("live")
    await goes_away_and_returns(world)
    await review(world)
    await morning(world)
    if when == "reservado":
        assert (await world.tick()).startswith("programado")
    if change == "terminado":
        await set_deal(world, status="expired", offer_end_reason="manual")
    else:
        async with world.session() as s:
            await world.deals(s).delete_deal((await ficha(world)).id)
            await s.commit()
    if when == "en cola":
        assert await send(world) == NOTHING
    else:
        await world.next_step()
        await world.publish()
    assert world.bot.posts == [] and silent_admin(world)
    if change == "terminado":
        assert (await ficha(world)).status == "expired"


async def test_un_fallo_con_uno_no_pierde_los_demas(world, monkeypatch):
    await world.mode("live")
    await published(world, 1, days=0, title="Producto uno A100")
    await morning(world)
    await published(world, 2, title="Producto dos B200")
    for n in (1, 2):
        world.amazon.offers[f"B0TEST000{n}"] = offer(n, price=60.0)
    original = AutopilotRepository.upsert_return

    async def broken(self, values, now):
        if values["asin"] == ASIN:
            await self.session.execute(select(func.no_existe()))
        return await original(self, values, now)
    monkeypatch.setattr(AutopilotRepository, "upsert_return", broken)
    assert await review(world) == 1
    [found] = await world.rows(AutopilotCandidate)
    assert found.asin == "B0TEST0002" and (await ficha(world)).admin_notified_at is None


# ── Con el automático parado ─────────────────────────────────────────────────

async def test_parado_esperan_y_caducan_sin_volver_a_admin(world):
    await world.mode("off")
    await goes_away_and_returns(world)
    assert await review(world) == 1
    await morning(world)
    assert await send(world) == "apagado"
    assert world.bot.posts == [] and silent_admin(world)
    await world.mode("live")                                  # a las pocas horas todavía vale
    async with world.session() as s:
        assert await AutopilotRepository(s).queue_size(world.now) == 1
    await world.mode("off")
    world.now += timedelta(days=1)
    await review(world)
    async with world.session() as s:
        assert await AutopilotRepository(s).queue_size(world.now) == 0
    assert silent_admin(world)


async def test_en_marcha_se_renueva_mientras_siga_en_oferta(world):
    await world.mode("live")
    await goes_away_and_returns(world)
    await review(world)
    for price, waiting in ((68.0, 1), (95.0, 0)):
        world.now += timedelta(days=1)
        world.amazon.offers[ASIN] = offer(1, price=price)
        await review(world)
        async with world.session() as s:
            assert await AutopilotRepository(s).queue_size(world.now) == waiting
    assert float((await candidate(world)).price) == 68.0


# ── Panel ────────────────────────────────────────────────────────────────────

async def test_el_panel_dice_de_donde_viene_y_cuando_salio(world):
    from app.modules.deal_autopilot.api.schemas import AutopilotStatus
    from app.modules.deal_autopilot.application.admin_service import AutopilotAdminService

    await world.mode("live")
    await goes_away_and_returns(world)
    sent = (await world.rows(TelegramPublication))[0].sent_at
    async with world.session() as s:
        await s.execute(update(TelegramPublication).values(sent_at=world.now - timedelta(days=12)))
        await s.commit()
    assert sent
    await review(world)
    await world.seed_queue(offer(2))
    async with world.session() as s:
        service = AutopilotAdminService(AutopilotRepository(s), world.settings)
        status = AutopilotStatus.model_validate(await service.status(world.now))
    rows = {q.asin: (q.origin, q.last_published_at) for q in status.queue}
    assert rows["B0TEST0002"] == ("search", None)
    origin, last = rows[ASIN]
    assert origin == "returned" and abs(last - (world.now - timedelta(days=12))) < timedelta(hours=8)


async def test_en_prueba_se_ensena_como_los_demas_y_no_toca_la_ficha(world):
    await world.mode("test")
    await goes_away_and_returns(world)
    assert await review(world) == 1
    before = await ficha(world)
    await morning(world)
    assert await world.tick() == f"prueba enviada ({ASIN})"
    assert len(world.bot.to(ADMIN)) == 1 and world.bot.to(MAIN) == []
    after = await ficha(world)
    assert (after.published_at, after.telegram_text, after.updated_at) == (
        before.published_at, before.telegram_text, before.updated_at)
    world.now += timedelta(hours=2)
    assert await world.tick() == NOTHING                      # ya enseñado: no se repite


# ── Publicado después de proponerse: cerrado ─────────────────────────────────

@pytest.mark.parametrize("which", ["el mismo", "una variante"])
async def test_si_lo_publica_el_dueno_no_sale_otra_vez_sin_una_bajada_nueva(world, which):
    await world.mode("live")
    await goes_away_and_returns(world)
    night = world.now
    assert await review(world) == 1
    await morning(world)
    if which == "el mismo":
        await world.manual(ASIN, world.now + timedelta(minutes=4), title=TITLE, deal_id=(await ficha(world)).id)
    else:
        world.amazon.offers["B0MANUAL01"] = offer(1)
        await world.manual("B0MANUAL01", world.now + timedelta(minutes=4), title=f"{TITLE} Negro")
    world.now += timedelta(minutes=4)
    await world.publish()
    forget(world)
    if which == "el mismo":
        assert await waiting(world) == 0                      # el panel ya no lo enseña
    world.now = night + timedelta(days=1)
    for _ in range(14):
        await one_day(world, turns=1)
    assert world.bot.to(MAIN) == [] and (await candidate(world)).status == "published"
    world.amazon.offers[ASIN] = offer(1, price=60.0)
    assert await days_until_out(world) == 0


async def test_si_en_la_cola_vuelve_al_precio_de_antes_ya_no_es_una_bajada(world):
    await world.mode("live")
    await published(world)
    world.amazon.offers[ASIN] = offer(1, price=60.0)
    assert await review(world) == 1
    world.now += timedelta(days=1)
    world.amazon.offers[ASIN] = offer(1)
    assert await days_until_out(world, limit=3) is None


# ── Descarte pasajero: vuelve cuando vence su plazo ──────────────────────────

GOES_WRONG = {
    "sin_stock": (dict(in_stock=False), 1), "no_disponible": (None, 1), "cambio_de_vendedor": (dict(seller_id=None), 1),
    "precio_ha_subido": (dict(price=79.0), 1), "textos_no_validos": ({}, 8), "telegram": ({}, 8), "tarjeta": ({}, 8),
}


@pytest.mark.parametrize("reason", GOES_WRONG)
async def test_un_descarte_pasajero_vuelve_a_la_cola_cuando_vence_su_plazo(world, monkeypatch, reason):
    change, days = GOES_WRONG[reason]
    await world.mode("live")
    o = await goes_away_and_returns(world)
    night = world.now
    await review(world)
    await morning(world)
    with monkeypatch.context() as patch:
        if change is None:
            del world.amazon.offers[ASIN]
        else:
            world.amazon.offers[ASIN] = offer(1, **change)
        if reason == "textos_no_validos":
            patch.setattr(world.writer, "write", AsyncMock(return_value=None))
        if reason == "tarjeta":
            patch.setattr(deal_photo, "build_deal_card", lambda data, image: None)
        world.bot.ok = reason != "telegram"
        for _ in range(3):
            await world.discover()
            await send(world)
            world.now += timedelta(minutes=30)
    assert ((await candidate(world)).status, (await candidate(world)).discard_reason) == ("discarded", reason)
    world.bot.ok, world.amazon.offers[ASIN] = True, o
    calls = len(world.amazon.calls)
    for _ in range(5):                                        # el mismo día no se vuelve a intentar
        await send(world)
    assert world.bot.to(MAIN) == [] and "offers" not in world.amazon.calls[calls:]
    world.now = night + timedelta(days=1)
    assert await days_until_out(world) == days - 1


async def test_si_a_la_noche_siguiente_sigue_agotado_vuelve_cuando_vuelva(world):
    """El plazo cuenta desde que salió, no desde una propuesta que no llegó a salir."""
    await world.mode("live")
    o = await goes_away_and_returns(world, price=88.0)
    night = world.now
    await review(world)
    await morning(world)
    world.amazon.offers[ASIN] = offer(1, price=88.0, in_stock=False)
    assert await send(world) == NONE_LEFT
    world.now = night + timedelta(days=1)
    await one_day(world)
    assert (await ficha(world)).status == "expired"
    world.amazon.offers[ASIN] = o
    assert await days_until_out(world) == 0


async def test_la_busqueda_no_se_queda_con_uno_descartado_que_va_a_volver(world):
    await world.mode("live")
    o = await goes_away_and_returns(world)
    night = world.now
    await review(world)
    await morning(world)
    world.amazon.offers[ASIN] = offer(1, in_stock=False)
    await send(world)
    world.amazon.offers[ASIN] = o
    world.amazon.pages = {t.key: [o] for t in TARGETS}
    await world.discover()
    assert ((await candidate(world)).origin, (await candidate(world)).status) == ("returned", "discarded")
    world.amazon.pages = {}
    world.now = night + timedelta(days=1)
    assert await days_until_out(world) == 0


async def test_al_volver_a_entrar_no_arrastra_el_plazo_del_descarte(world):
    await world.mode("live")
    await goes_away_and_returns(world)
    await review(world)
    async with world.session() as s:
        await s.execute(update(AutopilotCandidate).values(
            status="discarded", discard_reason="textos_no_validos", not_before=world.now + timedelta(days=7)))
        await s.commit()
    world.now += timedelta(days=1)
    world.amazon.offers[ASIN] = offer(1, price=60.0)
    assert await review(world) == 1 and await waiting(world) == 1


async def test_el_que_quita_el_dueno_de_la_cola_no_vuelve_en_su_plazo(world):
    await world.mode("live")
    await goes_away_and_returns(world)
    night = world.now
    await review(world)
    await morning(world)
    assert (await world.tick()).startswith("programado")
    async with world.session() as s:                          # borra la programación en el panel
        await s.execute(ScheduledDeal.__table__.delete())
        await s.commit()
    world.now = night + timedelta(days=1)
    for price in (90.0, 60.0, 60.0, 60.0):
        world.amazon.offers[ASIN] = offer(1, price=price)
        await one_day(world, turns=1)
    assert (await candidate(world)).discard_reason == "retirado_a_mano" and world.bot.to(MAIN) == []


# ── «Programar de nuevo» que no salió ────────────────────────────────────────

@pytest.mark.parametrize("how", ["precio", "stock", "minimo"])
async def test_programar_de_nuevo_que_no_sale_entra_cuando_vuelve_a_su_precio(world, how):
    await world.mode("live")
    price = 90.0 if how == "minimo" else 70.0
    o = await published(world, days=30, price=price)
    await morning(world)
    night = world.now - timedelta(hours=7, minutes=27)
    await world.manual(ASIN, world.now + timedelta(minutes=4), title=TITLE, offer_price=price,
                       discount_percentage=round(100 - price), deal_id=(await ficha(world)).id)
    world.now += timedelta(minutes=4)
    world.amazon.offers[ASIN] = offer(1, **{
        "precio": dict(price=95.0), "stock": dict(in_stock=False), "minimo": dict(price=95.0)}[how])
    await world.publish()
    assert world.bot.posts == [] and len(world.bot.notices) == 1 and (await ficha(world)).status == "active"
    [row] = await world.rows(ScheduledDeal)
    assert row.status in (ScheduledDealStatus.CANCELLED_PRICE, ScheduledDealStatus.CANCELLED_STOCK)
    forget(world)
    world.now = night + timedelta(days=1)
    world.amazon.offers[ASIN] = offer(1, price=price + 1)     # aún no ha vuelto a su precio
    assert await review(world) == 0
    world.now += timedelta(days=1)
    world.amazon.offers[ASIN] = o
    assert await days_until_out(world) == 0


# ── Dudas de Telegram ────────────────────────────────────────────────────────

@pytest.mark.parametrize("days,out", [(20, 0), (3, None)])
async def test_solo_bloquea_una_duda_reciente(world, days, out):
    world.settings.telegram_relay_enabled = True
    world.main_channel = MainChannelPublisher(
        world.settings, TelegramRelayRepository(lambda: AsyncSession(bind=world.engine, expire_on_commit=False)),
        SimpleNamespace(health=lambda: None))
    await world.mode("live")
    await goes_away_and_returns(world)
    at = world.now - timedelta(days=days)
    async with world.session() as s:
        s.add(TelegramRelay(key="vieja", channel_id=MAIN, content=f"https://www.amazon.es/dp/{ASIN}", title=TITLE,
                            state="sin_confirmar", source="panel", created_at=at, closed_at=at))
        await s.commit()
    assert await days_until_out(world, limit=4) == out
    if out is None:
        assert (await candidate(world)).discard_reason == "ya_en_el_canal"


# ── Variantes con la automática reservada ────────────────────────────────────

async def test_otra_variante_programada_con_la_automatica_reservada_la_frena(world):
    await world.mode("live")
    await goes_away_and_returns(world, back=offer(1, parent="B0PARENT01"))
    async with world.session() as s:
        s.add(AutopilotProduct(asin="B0MANUAL01", parent_asin="B0PARENT01"))
        await s.commit()
    await review(world)
    await morning(world)
    assert (await world.tick()).startswith("programado")
    await world.manual("B0MANUAL01", world.now + timedelta(days=2, minutes=4), title="Cascos inalámbricos Zeta Z900 Max")
    await world.next_step()
    await world.publish()
    assert world.bot.posts == [] and (await candidate(world)).discard_reason == "repetido"


# ── Parado caducan de verdad ─────────────────────────────────────────────────

@pytest.mark.parametrize("reviewed", [True, False])
@pytest.mark.parametrize("state", ["ready", "discarded"])
async def test_al_encender_no_reaparece_lo_caducado_salvo_que_baje_mas(world, reviewed, state):
    await world.mode("live")
    await goes_away_and_returns(world)
    await review(world)
    if state == "discarded":
        async with world.session() as s:
            await s.execute(update(AutopilotCandidate).values(
                status="discarded", discard_reason="sin_stock", not_before=world.now + timedelta(hours=12)))
            await s.commit()
    world.now += timedelta(hours=6)
    await world.mode("off")
    for _ in range(2):
        world.now += timedelta(days=1)
        if reviewed:
            await review(world)
    await world.mode("live")
    world.now += timedelta(hours=18)
    await review(world)
    assert await waiting(world) == 0
    world.now += timedelta(days=1)
    world.amazon.offers[ASIN] = offer(1, price=60.0)
    assert await review(world) == 1 and await waiting(world) == 1


async def test_una_noche_sin_respuesta_de_amazon_no_lo_caduca(world):
    await world.mode("live")
    await goes_away_and_returns(world)
    await review(world)
    world.now += timedelta(days=2, minutes=1)
    await review(world)
    assert await waiting(world) == 1


# ── Fecha de fin de Amazon ───────────────────────────────────────────────────

@pytest.mark.parametrize("own", [None, 60])
async def test_la_fecha_de_fin_de_amazon_no_impide_que_vuelva_otra_vez(world, own):
    await world.mode("live")
    await goes_away_and_returns(world)
    date = own and world.now + timedelta(days=own)
    await set_deal(world, expires_at=date)
    world.amazon.offers[ASIN] = offer(1, ends_at=world.now + timedelta(hours=20))
    night = world.now
    await one_day(world)
    [caption] = world.bot.to(MAIN)
    assert "Finaliza el" in caption                           # en Telegram sí se dice
    assert (await ficha(world)).expires_at == date            # en la ficha manda la del dueño
    forget(world)
    world.now = night + timedelta(days=1)
    world.amazon.offers[ASIN] = offer(1, price=97.0)
    await one_day(world)
    assert (await ficha(world)).offer_end_reason == "price_increase"
    world.now += timedelta(days=14)
    world.amazon.offers[ASIN] = offer(1, price=60.0)
    assert await days_until_out(world) == 0


# ── Lo que no puede perderse por el camino ───────────────────────────────────

async def test_el_que_vuelve_el_dia_8_entra_al_cumplir_los_10(world):
    await world.mode("live")
    await goes_away_and_returns(world, days=8)
    [sent] = await world.rows(TelegramPublication)
    out = await days_until_out(world)
    assert out in (2, 3)
    [_, again] = sorted(await world.rows(TelegramPublication), key=lambda p: p.sent_at)
    assert again.channel_id == MAIN and sent.channel_id == ADMIN


async def test_el_que_vuelve_el_dia_8_no_entra_si_entretanto_sale_una_variante(world):
    await world.mode("live")
    await goes_away_and_returns(world, days=8)
    night = world.now
    assert await review(world) == 0
    await morning(world)
    world.amazon.offers["B0MANUAL01"] = offer(1)
    await world.manual("B0MANUAL01", world.now + timedelta(minutes=4), title=f"{TITLE} Negro")
    world.now += timedelta(minutes=4)
    await world.publish()
    forget(world)
    world.now = night + timedelta(days=1)
    for _ in range(13):
        await one_day(world, turns=1)
    assert world.bot.to(MAIN) == [] and await world.count(AutopilotCandidate) == 0


async def test_el_que_vuelve_el_dia_8_y_se_va_no_entra(world):
    await world.mode("live")
    await goes_away_and_returns(world, days=8)
    await one_day(world)
    world.amazon.offers[ASIN] = offer(1, price=97.0)
    assert await days_until_out(world, limit=5) is None


@pytest.mark.parametrize("how", ["vuelve", "baja"])
async def test_un_corte_entre_la_revision_y_la_cola_se_recupera_a_la_noche_siguiente(world, how):
    await world.mode("live")
    if how == "vuelve":
        await goes_away_and_returns(world)
    else:
        await published(world)
        world.amazon.offers[ASIN] = offer(1, price=60.0)
    await review(world, cut=True)
    assert await world.count(AutopilotCandidate) == 0
    world.now += timedelta(days=1)
    assert await days_until_out(world) == 0


async def test_un_fallo_en_las_alertas_de_uno_no_tira_la_cola(world):
    await world.mode("live")
    await published(world, 1, days=0, title="Producto uno A100")
    await morning(world)
    await published(world, 2, title="Producto dos B200")
    for n in (1, 2):
        world.amazon.offers[f"B0TEST000{n}"] = offer(n, price=60.0)

    async def broken(deal):                                   # un fallo de la base de datos, el peor caso
        if deal.external_id == ASIN:
            await inspect(deal).async_session.execute(select(func.no_existe()))
    assert await review(world, alerts=broken) == 2
    assert await world.count(AutopilotCandidate) == 2


# ── Textos de la ficha ───────────────────────────────────────────────────────

@pytest.mark.parametrize("old", [
    "Se queda en 70,00 € con el cupón AHORRA10", "Usa AHORRA10 al pagar", "Aplica el cupón de la página",
    "Se queda en 70",                                         # el precio con el que salió, no el de ahora
])
async def test_los_textos_con_un_precio_o_un_cupon_antiguo_se_rehacen(world, old):
    await world.mode("live")
    await goes_away_and_returns(world, back=offer(1, price=60.0))
    await set_deal(world, short_description=old, description=f"Muy cómodos. {old}", coupon_code="AHORRA10")
    await one_day(world)
    assert len(world.bot.to(MAIN)) == 1
    deal = await ficha(world)
    assert (deal.short_description, deal.description, deal.coupon_code) == ("Sonido claro", "• Bueno", None)


async def test_lo_que_corrige_el_dueno_con_la_automatica_reservada_se_respeta(world):
    await world.mode("live")
    await goes_away_and_returns(world)
    await review(world)
    await morning(world)
    assert (await world.tick()).startswith("programado")
    mine = {"title": "Auriculares corregidos X100", "description": "Texto corregido", "brand": "Sony España"}
    async with world.session() as s:
        await world.deals(s).update_deal((await ficha(world)).id, dict(mine))
        await s.commit()
    await world.next_step()
    await world.publish()
    assert len(world.bot.to(MAIN)) == 1
    deal = await ficha(world)
    assert {key: getattr(deal, key) for key in mine} == mine
    assert (deal.status, float(deal.current_price)) == ("active", 70.0)


@pytest.mark.parametrize("fixed", ["Se queda en 65 €", "Con el cupón de la página"])
async def test_una_correccion_del_dueno_que_cita_el_precio_da_paso_al_texto_nuevo(world, fixed):
    """Nunca al antiguo del dueño, que es justo el que ha querido corregir."""
    await world.mode("live")
    await goes_away_and_returns(world)
    await review(world)
    await morning(world)
    assert (await world.tick()).startswith("programado")
    async with world.session() as s:
        await world.deals(s).update_deal(
            (await ficha(world)).id, {"short_description": fixed, "description": "Muy buena relación calidad-precio"})
        await s.commit()
    await world.next_step()
    await world.publish()
    deal = await ficha(world)
    assert (deal.short_description, deal.description) == ("Sonido claro", "Muy buena relación calidad-precio")


# ── Sin haber bajado desde la última vez no vuelve ───────────────────────────

async def was_really_100(world, price=100.0):
    """Que el filtro de precio inflado no tape lo que se prueba tras muchos días más barato."""
    async with world.session() as s:
        await AutopilotRepository(s).record_seen(offer(1, price=price), [], world.now.date() - timedelta(days=30))
        await s.commit()


async def by_hand(world, price, *, variant=False, previous=100):
    """El dueño lo manda a Telegram con «Enviar», a él o a otra variante."""
    async with world.session() as s:
        deal = (await ficha(world)).id
        if variant:
            other = await world.deals(s).create_deal({
                "title": f"{TITLE} Negro", "external_id": "B0MANUAL01", "current_price": price, "previous_price": previous,
                "affiliate_url": "https://www.amazon.es/dp/B0MANUAL01", "brand": "Sony", "category_id": world.root,
            }, AUTHOR)
            other.published_at, deal = world.now, other.id
        s.add(TelegramPublication(deal_id=deal, channel_id=MAIN, channel_kind="main", source="panel", text="x",
                                  price=price, previous_price=previous, sent_at=world.now))
        await s.commit()


@pytest.mark.parametrize("planned,real", [(90.0, 85.0), (70.0, 62.0), (70.0, 64.0)])
async def test_publicado_rebajado_por_el_dueno_no_sale_otra_vez_al_mismo_precio(world, planned, real):
    await world.mode("live")
    world.amazon.offers[ASIN] = offer(1, price=real)
    await world.manual(ASIN, world.now + timedelta(minutes=4), title=TITLE, offer_price=planned,
                       discount_percentage=round(100 - planned))
    world.now += timedelta(minutes=4)
    await world.publish()
    assert float((await ficha(world)).current_price) == real
    await was_really_100(world)
    world.now += timedelta(days=1) - timedelta(hours=7, minutes=31)
    forget(world)
    for _ in range(14):
        await one_day(world, turns=1)
    assert world.bot.to(MAIN) == [] and await world.count(AutopilotCandidate) == 0
    world.amazon.offers[ASIN] = offer(1, price=real - 10)
    assert await days_until_out(world) == 0


@pytest.mark.parametrize("variant", [False, True])
async def test_bajo_antes_de_tiempo_y_el_dueno_lo_publico_a_ese_precio(world, variant):
    await world.mode("live")
    await published(world, days=3, price=90.0, offer_price=90.0)
    await was_really_100(world)
    world.amazon.offers[ASIN] = offer(1, price=82.0)
    for _ in range(2):
        await one_day(world, turns=1)
    await by_hand(world, 82, variant=variant)
    for _ in range(16):
        await one_day(world, turns=1)
    assert world.bot.to(MAIN) == [] and await world.count(AutopilotCandidate) == 0
    world.amazon.offers[ASIN] = offer(1, price=75.0)
    assert await days_until_out(world) == 0


async def test_una_variante_mas_cara_no_hace_que_se_repita_la_suya(world):
    """La de 55" sale a 855 y después la de 65" a 1.368: para la de 55" cuenta también lo suyo."""
    await world.mode("live")
    world.amazon.offers[ASIN] = offer(1, price=855.0, previous=1000.0)
    await world.manual(ASIN, world.now + timedelta(minutes=4), title=TITLE, offer_price=900, regular_price=1000,
                       discount_percentage=10)
    world.now += timedelta(minutes=4)
    await world.publish()
    assert float((await ficha(world)).current_price) == 855
    await was_really_100(world, 1000.0)
    world.now += timedelta(days=5) - timedelta(hours=7, minutes=31)
    forget(world)
    await by_hand(world, 1368, variant=True, previous=1600)
    for _ in range(16):
        await one_day(world, turns=1)
    assert world.bot.to(MAIN) == [] and await world.count(AutopilotCandidate) == 0
    world.amazon.offers[ASIN] = offer(1, price=760.0, previous=1000.0)
    assert await days_until_out(world) == 0


async def test_unos_centimos_menos_no_son_una_bajada(world):
    await world.mode("live")
    await published(world, days=1)
    await by_hand(world, 62)
    world.now += timedelta(days=12)
    world.amazon.offers[ASIN] = offer(1, price=61.9)
    assert await days_until_out(world, limit=3) is None


@pytest.mark.parametrize("when", ["de noche", "preparar", "publicar"])
async def test_si_vuelve_al_precio_de_la_ultima_vez_antes_de_salir_no_sale(world, when):
    """Con una bajada pequeña, el margen de subida hasta publicarlo llegaba al de antes."""
    await world.mode("live")
    await published(world)
    world.amazon.offers[ASIN] = offer(1, price=66.0)
    assert await review(world) == 1
    if when == "de noche":
        world.now += timedelta(days=1)
        world.amazon.offers[ASIN] = offer(1)
        await review(world)
    await morning(world)
    if when == "de noche":
        assert await waiting(world) == 0
        return
    if when == "publicar":
        assert (await world.tick()).startswith("programado")
    world.amazon.offers[ASIN] = offer(1)
    await send(world)
    assert world.bot.to(MAIN) == [] and (await candidate(world)).discard_reason == "precio_ha_subido"


# ── Lo que quita el dueño ────────────────────────────────────────────────────

async def cancelled_again(world, price=90.0):
    """«Programar de nuevo» que no sale porque a su hora ha subido."""
    await morning(world)
    night = world.now - timedelta(hours=7, minutes=27)
    await world.manual(ASIN, world.now + timedelta(minutes=4), title=TITLE, deal_id=(await ficha(world)).id)
    world.now += timedelta(minutes=4)
    world.amazon.offers[ASIN] = offer(1, price=price)
    await world.publish()
    forget(world)
    world.now = night + timedelta(days=1)
    world.amazon.offers[ASIN] = offer(1)


@pytest.mark.parametrize("draft", [False, True])
async def test_el_que_quita_el_dueno_no_vuelve_aunque_viniera_de_una_cancelada(world, draft):
    await world.mode("live")
    if draft:
        await not_sent(world, "precio", days=2)
        world.amazon.offers[ASIN] = offer(1)
    else:
        await published(world, days=30)
        await cancelled_again(world)
    night = world.now
    assert await review(world) == 1
    await morning(world)
    assert (await world.tick()).startswith("programado")
    async with world.session() as s:
        [row] = await world.rows(ScheduledDeal)
        await world.schedule(s).delete(row.id)                # en el panel: recupera la cancelada
        await s.commit()
    world.now += timedelta(minutes=5)
    await world.tick()
    await was_really_100(world)
    world.now = night + timedelta(days=1)
    world.amazon.offers[ASIN] = offer(1, price=60.0)
    for _ in range(6):
        await one_day(world, turns=1)
    assert world.bot.to(MAIN) == [] and (await candidate(world)).discard_reason == "retirado_a_mano"


async def test_una_cancelacion_posterior_a_quitarlo_si_lo_trae(world):
    await world.mode("live")
    await goes_away_and_returns(world, days=30)
    night = world.now
    await review(world)
    await morning(world)
    assert (await world.tick()).startswith("programado")
    async with world.session() as s:
        [row] = await world.rows(ScheduledDeal)
        await world.schedule(s).delete(row.id)
        await s.commit()
    world.now += timedelta(minutes=5)
    await world.tick()
    world.now = night + timedelta(days=1)
    await cancelled_again(world)
    assert await days_until_out(world) == 0


@pytest.mark.parametrize("noticed", [True, False])
async def test_si_el_dueno_la_hace_suya_y_no_sale_vuelve_a_la_cola(world, noticed):
    """Retocar la automática en el panel no es quitarla."""
    await world.mode("live")
    await goes_away_and_returns(world, days=30)
    night = world.now
    await review(world)
    await morning(world)
    assert (await world.tick()).startswith("programado")
    async with world.session() as s:
        [row] = await world.rows(ScheduledDeal)
        await world.schedule(s).update(row.id, {"telegram_text": "Retocado por el dueño"})
        await s.commit()
    if noticed:
        await world.tick()
    world.amazon.offers[ASIN] = offer(1, price=90.0)
    await world.next_step()
    await world.publish()
    [row] = await world.rows(ScheduledDeal)
    assert row.status == ScheduledDealStatus.CANCELLED_PRICE
    await world.tick()
    forget(world)
    world.now = night + timedelta(days=1)
    world.amazon.offers[ASIN] = offer(1)
    assert await days_until_out(world) == 0


# ── No se insiste sin fin ────────────────────────────────────────────────────

@pytest.mark.parametrize("change", [
    dict(condition="Used"), dict(seller_id=None), dict(ends_at="pronto"),
])
async def test_a_los_14_dias_deja_de_intentarse_hasta_que_baje(world, change):
    await world.mode("live")
    await goes_away_and_returns(world)
    tries = []
    for day in range(25):
        soon = {"ends_at": world.now + timedelta(hours=8)} if "ends_at" in change else change
        world.amazon.offers[ASIN] = offer(1, **soon)
        world.amazon.calls.clear()
        await one_day(world, turns=1)
        if "offers" in world.amazon.calls:
            tries.append(day)
    assert world.bot.to(MAIN) == [] and tries[-1] in (13, 14) and len(tries) <= 15
    world.amazon.offers[ASIN] = offer(1, price=60.0)
    assert await days_until_out(world) == 0


async def test_el_que_ya_no_llega_al_10_no_se_intenta_y_vuelve_si_llega(world):
    await world.mode("live")
    o = await goes_away_and_returns(world, price=88.0)
    assert await review(world) == 1
    world.now += timedelta(days=1)
    world.amazon.offers[ASIN] = offer(1, price=92.0)
    forget(world)
    for _ in range(4):
        await one_day(world, turns=1)
    assert "offers" not in world.amazon.calls and (await ficha(world)).status == "active"
    assert await waiting(world) == 0
    world.amazon.offers[ASIN] = o
    assert await days_until_out(world) == 0


# ── Lo que se perdía ─────────────────────────────────────────────────────────

@pytest.mark.parametrize("nights", [3, 20])
@pytest.mark.parametrize("low,high", [(60.0, 70.0), (55.0, 63.0)])
async def test_baja_no_sale_y_vuelve_a_bajar_dias_despues(world, nights, low, high):
    await world.mode("live")
    await published(world)
    await was_really_100(world)
    world.amazon.offers[ASIN] = offer(1, price=low)
    night = world.now
    assert await review(world) == 1
    await morning(world)
    world.amazon.offers[ASIN] = offer(1, price=low, in_stock=False)
    assert await send(world) == NONE_LEFT
    world.now = night + timedelta(days=1)
    world.amazon.offers[ASIN] = offer(1, price=high)
    for _ in range(nights):
        await one_day(world, turns=1)
    assert world.bot.to(MAIN) == []
    world.amazon.offers[ASIN] = offer(1, price=low)
    assert await days_until_out(world) == 0


@pytest.mark.parametrize("what", ["otra revisión", "el dueño corrige el precio"])
async def test_otra_lectura_el_mismo_dia_no_borra_que_ha_vuelto(world, what):
    await world.mode("live")
    await goes_away_and_returns(world, days=8)
    night = world.now
    assert await review(world) == 0
    world.now += timedelta(hours=9)
    if what == "otra revisión":
        assert await review(world) == 0
    else:
        async with world.session() as s:
            deal = await s.get(Deal, (await ficha(world)).id)
            await CatalogRepository(s).record_deal_price(deal, now=world.now)
            await s.commit()
    world.now = night + timedelta(days=1)
    assert await days_until_out(world) in (1, 2)
