"""Publicación automática de principio a fin contra PostgreSQL real, con Amazon,
IA y Telegram simulados. Usa un esquema propio que se borra al terminar."""

import asyncio
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from urllib.parse import urlsplit

import pytest
import pytest_asyncio
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core import events
from app.core.base import Base
from app.core.config import Settings, get_settings
from app.modules.catalog.domain.models import PriceHistory, Product, ProductListing
from app.modules.catalog.domain.offer_rules import Observation
from app.modules.catalog.infrastructure.repository import CatalogRepository
from app.modules.categories.domain.models import Category
from app.modules.deal_autopilot.application import health
from app.modules.deal_autopilot.application.copywriter import AIUnavailable
from app.modules.deal_autopilot.application.discover import DiscoverDeals
from app.modules.deal_autopilot.application.policy import AutopilotPolicy
from app.modules.deal_autopilot.application.prepare import PrepareDeal
from app.modules.deal_autopilot.domain.links import affiliate_link
from app.modules.deal_autopilot.domain.models import AutopilotCandidate, AutopilotProduct, AutopilotState
from app.modules.deal_autopilot.domain.rhythm import MADRID
from app.modules.deal_autopilot.domain.rules import AMAZON_ES_MERCHANT_ID, Offer
from app.modules.deal_autopilot.domain.targets import TARGETS
from app.modules.deal_autopilot.infrastructure.amazon_search import BudgetedAmazon
from app.modules.deal_autopilot.infrastructure.repository import AutopilotRepository
from app.modules.deals.application.deal_service import DealService
from app.modules.deals.domain.models import Deal
from app.modules.deals.infrastructure.repository import DealRepository
from app.modules.facebook.application.publisher import FacebookPublisher
from app.modules.facebook.application.queue import queue_facebook_post
from app.modules.facebook.domain.models import FacebookPost
from app.modules.facebook.infrastructure.repository import FacebookRepository
from app.modules.products.application.preview_product_from_url import ProductProviderBusyError
from app.modules.products.domain.entities import ProductPreview
from app.modules.scheduled_deals.api.schemas import ScheduledDealResponse
from app.modules.scheduled_deals.application.auto_release import AutoScheduleCoordinator
from app.modules.scheduled_deals.application import publication_worker
from app.modules.scheduled_deals.application.publication_worker import UNCONFIRMED, ScheduledPublicationWorker
from app.modules.scheduled_deals.application.schedule_service import ScheduleService
from app.modules.scheduled_deals.domain.exceptions import ScheduledDealBeingSent
from app.modules.scheduled_deals.domain.models import ScheduledDeal, ScheduledDealStatus
from app.modules.scheduled_deals.infrastructure.repository import ScheduledDealRepository
from app.modules.scheduled_tasks.application.price_check_handler import ListingCheck, PriceCheckHandler
from app.modules.stores.domain.models import Store
from app.modules.telegram.application import deal_photo
from app.modules.telegram.application.publications import PublicationRecorder
from app.modules.telegram.domain.exceptions import TelegramAlreadyPublished, TelegramPublicationInProgress
from app.modules.telegram.domain.models import TelegramPublication, TelegramRelay
from app.modules.telegram.infrastructure.publication_repository import TelegramPublicationRepository

pytestmark = [
    pytest.mark.integration,
    pytest.mark.asyncio,
    # Crean y borran tablas: solo en una BD desechable, nunca en Supabase.
    pytest.mark.skipif("supabase" in (urlsplit(get_settings().database_url or "").hostname or ""),
                       reason="solo contra una BD desechable"),
]

MAIN, ADMIN = "-1001", "-1002"
AUTHOR = str(uuid.uuid4())
FAMILIES = ("audio", "pc", "moviles", "hogar")


def next_day_at(hour: int, minute: int = 0) -> datetime:
    """Una hora de mañana en España: el servicio exige programar en el futuro."""
    day = datetime.now(MADRID).date() + timedelta(days=1)
    return datetime(day.year, day.month, day.day, hour, minute, 1, tzinfo=MADRID).astimezone(timezone.utc)


def offer(n: int, *, title: str | None = None, parent: str | None = None, price=70.0, previous=100.0,
          brand="Sony", **changes) -> Offer:
    asin = f"B0TEST{n:04d}"
    return Offer(
        asin=asin, raw_title=title or f"Sony Modelo{n} Pro, producto {n}", brand=brand, parent_asin=parent, price=price,
        previous_price=previous, image_url="https://m.media-amazon.com/x.jpg", images=("https://m.media-amazon.com/x.jpg",),
        sold_by_amazon=True, affiliate_url=affiliate_link(asin, "nuestro-21"),
        **{"seller_id": AMAZON_ES_MERCHANT_ID, "in_stock": True, "condition": "New", **changes},
    )


class Amazon:
    """Las dos vías a Amazon: la del buscador y la del worker."""

    def __init__(self):
        self.offers: dict[str, Offer] = {}
        self.pages: dict[str, list[Offer]] = {}
        self.calls: list[str] = []
        self.error: Exception | None = None
        self.on_preview = None

    def _call(self, name):
        self.calls.append(name)
        if self.error:
            raise self.error

    def search_offers(self, target, page, rules):
        self._call("search")
        return self.pages.get(target.key, []) if page == 1 else []

    def fetch_offers(self, asins):
        self._call("offers")
        return {a: self.offers[a] for a in asins if a in self.offers}

    def fetch_parents(self, asins):
        self._call("parents")
        return {a: self.offers[a].parent_asin or "" for a in asins if a in self.offers}

    def get_product_preview(self, asin):
        self._call("preview")
        if self.on_preview:
            self.on_preview()
        o = self.offers.get(asin)
        return o and ProductPreview(asin=asin, current_price=o.price, original_price=o.previous_price, in_stock=o.in_stock,
                                     seller_id=o.seller_id, reference_basis=o.basis_type)


class Writer:
    def __init__(self):
        self.error, self.calls = None, 0
        self.ids = (None, None)

    async def write(self, offer, title, target, nodes):
        self.calls += 1
        if self.error:
            raise self.error
        node = next(n for n in nodes if n.slug == target.subcategory) if target else None
        return {"title": title, "telegram": "Suena de maravilla en casa.", "short": "Sonido claro", "long": "• Bueno",
                "category_id": node and node.parent_id, "subcategory_id": node and node.id, "tags": ["#Audio"]}


class Bot:
    last_error = None
    last_delivery_unknown = False

    def __init__(self):
        self.posts, self.notices, self.ok, self.last_message_id = [], [], True, 0
        self.on_send = None

    def download_image(self, url, deadline=None):
        return b"foto"

    def send_photo_bytes(self, content, chat_id=None, caption="", entities=None, deadline=None):
        if self.on_send:
            self.on_send()
        if not self.ok:
            return False
        self.last_message_id += 1
        self.posts.append((chat_id, caption))
        return True

    def send_preformatted(self, text, entities, image_url=None, chat_id=None):
        return self.send_photo_bytes(b"", chat_id, text)

    def send_admin_notification(self, text, chat_id=None):
        self.notices.append((chat_id, text))
        return True

    def to(self, chat):
        """Publicaciones de ese canal, sin contar la copia «versión WhatsApp»."""
        return [caption for target, caption in self.posts if target == chat and "🌐" not in caption]


class World:
    def __init__(self, engine):
        self.engine = engine
        self.amazon, self.writer, self.bot = Amazon(), Writer(), Bot()
        self.published, self.alerts = [], []
        self.main_channel = None  # solo lo ponen las pruebas del mensajero
        self.now = next_day_at(10, 1)
        self.settings = Settings(
            telegram_enabled=True, telegram_bot_token="t", telegram_main_channel_id=MAIN, telegram_admin_channel_id=ADMIN, amazon_affiliate_tag="nuestro-21",
            blog_autopublish_author_id=AUTHOR, facebook_enabled=True, facebook_access_token="t", facebook_page_id="1",
        )

    @asynccontextmanager
    async def session(self):
        async with AsyncSession(self.engine, expire_on_commit=False) as session:
            yield session

    def budgeted(self, repo):
        async def no_wait(_):
            pass
        return BudgetedAmazon(self.amazon, repo, self.settings, sleep=no_wait)

    @staticmethod
    def deals(session):
        return DealService(DealRepository(session), catalog=CatalogRepository(session))

    async def mode(self, mode: str, **values):
        async with self.session() as s:
            repo = AutopilotRepository(s)
            await repo.ensure_state()
            await repo.update_state(mode=mode, mode_changed_at=self.now, heartbeat_at=self.now, **values)
            await s.commit()

    async def discover(self):
        async with self.session() as s:
            repo = AutopilotRepository(s)
            return await DiscoverDeals(repo, self.budgeted(repo), self.settings).run(self.now)

    async def tick(self, clock=None):
        async with self.session() as s:
            repo, scheduled = AutopilotRepository(s), ScheduledDealRepository(s)
            return await PrepareDeal(
                repo, scheduled, ScheduleService(scheduled, self.deals(s)), self.budgeted(repo), self.writer, self.bot,
                self.settings, clock=clock or (lambda: self.now),
            ).tick(self.now)

    def worker(self, session):
        repo = ScheduledDealRepository(session)
        return ScheduledPublicationWorker(
            session, repo, self.amazon, self.bot, MAIN, ADMIN,
            publications=PublicationRecorder(TelegramPublicationRepository(session), DealRepository(session),
                                             self.settings, "scheduled"),
            auto_policy=AutopilotPolicy(AutopilotRepository(session), repo, self.deals(session), self.settings),
            main_channel=self.main_channel,
        )

    async def publish(self, at: datetime | None = None):
        async with self.session() as s:
            await self.worker(s).process_due(at or self.now)
            await s.commit()

    def schedule(self, session):
        repo, deals = ScheduledDealRepository(session), self.deals(session)
        return ScheduleService(repo, deals, AutoScheduleCoordinator(repo, deals))

    async def next_step(self, minutes=4):
        """De preparar (minuto 1) a publicar (minuto 5) y vuelta."""
        self.now += timedelta(minutes=minutes)

    async def manual(self, asin: str, at: datetime, title="Producto del dueño X100", **extra):
        async with self.session() as s:
            repo, deals = ScheduledDealRepository(s), self.deals(s)
            row = await ScheduleService(repo, deals, AutoScheduleCoordinator(repo, deals)).create({
                "asin": asin, "title": title, "offer_price": 70, "regular_price": 100, "discount_percentage": 30,
                "affiliate_url": f"https://www.amazon.es/dp/{asin}?tag=nuestro-21", "brand": "Sony",
                "telegram_channel_id": ADMIN, "image_url": "https://m.media-amazon.com/x.jpg",
                "category_id": self.root, "scheduled_at": at.replace(second=0), **extra,
            }, AUTHOR)
            await s.commit()
            return row.id

    async def rows(self, model, **filters):
        async with self.session() as s:
            return list((await s.execute(select(model).filter_by(**filters))).scalars())

    async def count(self, model):
        async with self.session() as s:
            return (await s.execute(select(func.count()).select_from(model))).scalar_one()

    async def waiting_for_a_lock(self) -> bool:
        async with self.engine.connect() as conn:
            return await conn.scalar(text(
                "SELECT count(*) > 0 FROM pg_stat_activity WHERE wait_event_type = 'Lock' "
                "AND application_name = current_setting('application_name')"
            ))

    async def seed_queue(self, *offers: Offer):
        """Deja en cola estos productos pasando por el buscador de verdad."""
        async with self.session() as s:
            await AutopilotRepository(s).update_state(target_cursor=0)
            await s.commit()
        for target, o in zip(TARGETS, offers, strict=False):
            self.amazon.pages[target.key] = [o]
            self.amazon.offers[o.asin] = o
        self.settings.autopilot_targets_per_run = max(6, len(offers))
        await self.discover()
        self.amazon.pages.clear()
        self.amazon.calls.clear()


@pytest_asyncio.fixture
async def world(monkeypatch):
    monkeypatch.setattr(deal_photo, "build_deal_card", lambda data, image: b"TARJETA")
    schema = f"autopilot_{uuid.uuid4().hex[:10]}"
    url = get_settings().database_url
    admin = create_async_engine(url, connect_args={"statement_cache_size": 0})
    async with admin.begin() as conn:
        await conn.execute(text(f"CREATE SCHEMA {schema}"))
    engine = create_async_engine(
        url, connect_args={"statement_cache_size": 0, "server_settings": {"search_path": schema, "application_name": schema}}
    )
    world = World(engine)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with world.session() as s:
        s.add(Store(name="Amazon", slug="amazon"))
        roots = [Category(name=slug.title(), slug=slug) for slug in FAMILIES]
        s.add_all(roots)
        await s.flush()
        for i, slug in enumerate(dict.fromkeys(t.subcategory for t in TARGETS)):
            s.add(Category(name=slug, slug=slug, parent_id=roots[i % len(roots)].id))
        world.root = str(roots[0].id)
        await s.commit()

    before = {k: list(v) for k, v in events._handlers.items()}
    events.clear()
    events.subscribe(events.DealPostPublished, world.published.append)
    events.subscribe(events.AdminAlert, lambda e: world.alerts.append(e.text))
    yield world
    events.clear()
    events._handlers.update(before)
    await engine.dispose()
    async with admin.begin() as conn:
        await conn.execute(text(f"DROP SCHEMA {schema} CASCADE"))
    await admin.dispose()


# ── Apagado ──────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("saved", [False, True])
async def test_apagado_no_busca_ni_programa_ni_envia(world, saved):
    if saved:
        await world.mode("off")
    world.amazon.pages[TARGETS[0].key] = [offer(1)]
    assert await world.discover() == "apagado"
    assert await world.tick() == "apagado"
    await world.publish()
    assert world.amazon.calls == [] and world.bot.posts == [] and world.bot.notices == []
    assert [await world.count(m) for m in (ScheduledDeal, Deal, AutopilotCandidate, AutopilotProduct)] == [0] * 4
    if saved:
        [state] = await world.rows(AutopilotState)
        assert state.amazon_calls == 0


async def test_apagar_con_una_reservada_la_retira_sin_rastro(world):
    await world.mode("live")
    await world.seed_queue(offer(1))
    assert (await world.tick()).startswith("programado")
    await world.mode("off")
    await world.next_step()
    await world.publish()
    assert world.bot.posts == [] and world.amazon.calls == ["offers"]
    assert await world.count(ScheduledDeal) == 0 and await world.count(Deal) == 0
    [candidate] = await world.rows(AutopilotCandidate)
    assert candidate.status == "ready"


# ── En marcha ────────────────────────────────────────────────────────────────

async def test_en_marcha_publica_en_el_canal_principal_la_web_y_las_redes(world):
    await world.mode("live")
    await world.seed_queue(offer(1))
    assert (await world.tick()).startswith("programado B0TEST0001")
    [row] = await world.rows(ScheduledDeal)
    assert (row.origin, row.telegram_channel_id, row.status) == ("auto", MAIN, ScheduledDealStatus.SCHEDULED)
    await world.next_step()
    await world.publish()

    [caption] = world.bot.to(MAIN)
    assert "🛒 Ver en Amazon" in caption and "amazon.es" not in caption
    [deal] = await world.rows(Deal)
    assert (deal.status, deal.source) == ("active", "auto")
    assert deal.affiliate_url == "https://www.amazon.es/dp/B0TEST0001?tag=nuestro-21"
    [event] = world.published
    assert event.automatic and event.channel_id == MAIN and "tag=nuestro-21" in event.text
    [publication] = await world.rows(TelegramPublication)
    assert publication.channel_kind == "main"
    assert world.alerts == []

    world.now += timedelta(minutes=1)
    await world.tick()
    [candidate] = await world.rows(AutopilotCandidate)
    assert candidate.status == "published"


async def test_no_se_programan_dos_a_la_vez_y_se_respeta_el_ritmo(world):
    await world.mode("live")
    await world.seed_queue(offer(1), offer(2), offer(3))
    await world.tick()
    assert await world.tick() == "ya hay una programada"
    await world.next_step()
    await world.publish()
    sent_at = world.now
    results = []
    for _ in range(12):
        world.now += timedelta(minutes=1)
        results.append(await world.tick())
        world.now += timedelta(minutes=4)
        await world.publish()
    assert len(world.bot.to(MAIN)) == 2          # tres en cola: una por hora
    assert world.now - sent_at == timedelta(hours=1)
    assert results.count("todavía no toca") == 11


async def test_con_buena_cola_acelera_a_15_minutos(world):
    await world.mode("live")
    await world.seed_queue(*(offer(n) for n in range(1, 25)))
    for _ in range(12):
        await world.tick()
        world.now += timedelta(minutes=4)
        await world.publish()
        world.now += timedelta(minutes=1)
    assert len(world.bot.to(MAIN)) == 4
    [state] = await world.rows(AutopilotState)
    assert state.interval_minutes == 15


async def test_sin_chollos_buenos_no_publica_ni_avisa(world):
    await world.mode("live")
    await world.seed_queue(offer(1, price=95.0), offer(2, price=40.0), offer(3, brand="NADIE"))
    assert await world.tick() == "sin chollos que cumplan los filtros"
    async with world.session() as s:
        counts = await AutopilotRepository(s).filter_counts(world.now.date() - timedelta(days=1))
    assert (counts["seen"], counts["passed"]) == (3, 0)
    assert {f["reason"]: f["only_this"] for f in counts["filters"]} == {
        "descuento_bajo": 1, "descuento_excesivo": 1, "marca_no_admitida": 1}
    assert world.bot.posts == [] and world.alerts == []


async def test_fuera_de_horario_no_programa(world):
    await world.mode("live")
    await world.seed_queue(offer(1))
    world.now = next_day_at(23, 56) + timedelta(days=0)
    assert await world.tick() == "fuera de horario"      # sería a las 00:00
    world.now = next_day_at(7, 51)
    assert await world.tick() == "fuera de horario"      # las 7:55
    world.now = next_day_at(7, 56)
    assert (await world.tick()).startswith("programado")  # las 8:00


async def test_una_automatica_atrasada_por_una_parada_no_sale_a_deshora(world):
    await world.mode("live")
    await world.seed_queue(offer(1))
    await world.tick()
    world.now += timedelta(hours=1)
    await world.publish()
    assert world.bot.posts == [] and await world.count(ScheduledDeal) == 0


@pytest.mark.parametrize("change,reason", [
    ({"price": 80.0}, "precio_ha_subido"), ({"price": 95.0}, "descuento_bajo"), ({"price": 45.0}, "descuento_excesivo"),
    ({"in_stock": False}, "sin_stock"), ({"previous": 120.0}, "precio_anterior_ha_cambiado"),
])
async def test_si_la_oferta_cambia_a_ultima_hora_no_sale(world, change, reason):
    await world.mode("live")
    await world.seed_queue(offer(1))
    await world.tick()
    stock = change.pop("in_stock", True)
    changed = offer(1, **change)
    world.amazon.offers[changed.asin] = changed if stock else Offer(**{**changed.__dict__, "in_stock": False})
    await world.next_step()
    await world.publish()
    assert world.bot.posts == [] and await world.count(Deal) == 0
    [candidate] = await world.rows(AutopilotCandidate)
    assert (candidate.status, candidate.discard_reason) == ("discarded", reason)


async def test_telegram_caido_se_reintenta_y_no_deja_rastro(world):
    await world.mode("live")
    await world.seed_queue(offer(1))
    await world.tick()
    world.bot.ok = False
    await world.next_step()
    await world.publish()
    assert await world.count(ScheduledDeal) == 0 and await world.count(Deal) == 0 and world.published == []
    world.bot.ok = True
    world.now += timedelta(minutes=31)
    assert (await world.tick()).startswith("programado")
    await world.next_step()
    await world.publish()
    assert len(world.bot.to(MAIN)) == 1


FICHA = ("title", "slug", "short_description", "description", "telegram_text", "current_price", "previous_price",
         "discount_percentage", "coupon_code", "image_url", "images", "affiliate_url", "category_id", "brand", "source",
         "status", "offer_end_reason", "published_at", "scheduled_for", "expires_at", "created_by", "updated_at")
HISTORIAL = ("id", "deal_id", "title", "telegram_text", "offer_price", "scheduled_at", "status", "origin",
             "cancellation_reason", "auto_data", "created_at", "updated_at")


async def owner_page(world, status, *, scheduled=True):
    """Ficha escrita por el dueño hace 40 días, con su programación de entonces."""
    async with world.session() as s:
        deal = Deal(
            title="Título del dueño", slug="viejo", short_description="corta", description="larga", telegram_text="post",
            current_price=90, previous_price=120, discount_percentage=25, coupon_code="CUPON10",
            image_url="https://storage/recortada.webp", images=["https://storage/a.webp"], affiliate_url="https://link.amazon/x",
            status=status, external_id="B0TEST0001", category_id=world.root, source="manual", brand="Sony",
            offer_end_reason="price_increase" if status == "expired" else None, published_at=world.now - timedelta(days=40),
        )
        s.add(deal)
        await s.flush()
        if scheduled:
            s.add(ScheduledDeal(
                deal_id=deal.id, asin="B0TEST0001", title="La de entonces", telegram_text="post", offer_price=90,
                affiliate_url="https://link.amazon/x", scheduled_at=world.now - timedelta(days=40),
                status=ScheduledDealStatus.PUBLISHED,
            ))
        await s.commit()
    return await snapshot(world)


async def snapshot(world):
    return ([{k: getattr(d, k) for k in FICHA} for d in await world.rows(Deal)],
            [{k: getattr(r, k) for k in HISTORIAL} for r in await world.rows(ScheduledDeal)])


@pytest.mark.parametrize("status", ["active", "expired"])
@pytest.mark.parametrize("why", ["apagar", "precio", "telegram", "tarjeta", "manual", "borrar"])
async def test_una_automatica_que_no_sale_no_toca_la_ficha_ni_su_programacion(world, status, why):
    before = await owner_page(world, status)
    await world.mode("live")
    await world.seed_queue(offer(1))
    assert (await world.tick()).startswith("programado")
    assert (await snapshot(world))[0] == before[0]      # tampoco mientras espera su hora
    [pending] = await world.rows(ScheduledDeal, status=ScheduledDealStatus.SCHEDULED)
    if why == "apagar":
        await world.mode("off")
    elif why == "precio":
        world.amazon.offers["B0TEST0001"] = offer(1, price=99.0)
    elif why == "telegram":
        world.bot.ok = False
    elif why == "tarjeta":
        world.bot.download_image = lambda url, deadline=None: None
    elif why == "manual":
        await world.manual("B0MANUAL01", world.now + timedelta(minutes=9))
    elif why == "borrar":
        async with world.session() as s:
            await world.schedule(s).delete(pending.id)
            await s.commit()
    await world.next_step()
    await world.publish()
    assert world.bot.to(MAIN) == []
    after = await snapshot(world)
    mine = [[row for row in rows if row.get("title") != "Producto del dueño X100"] for rows in after]
    assert mine == list(before)


async def test_borrar_del_calendario_una_automatica_nueva_no_deja_borrador_y_no_vuelve(world):
    await world.mode("live")
    await world.seed_queue(offer(1))
    await world.tick()
    [row] = await world.rows(ScheduledDeal)
    async with world.session() as s:
        await world.schedule(s).delete(row.id)
        await s.commit()
    assert await world.count(Deal) == 0 and await world.count(ScheduledDeal) == 0
    await world.tick()
    [candidate] = await world.rows(AutopilotCandidate)
    assert (candidate.status, candidate.discard_reason) == ("discarded", "retirado_a_mano")


@pytest.mark.parametrize("status", ["active", "expired"])
async def test_al_salir_reaprovecha_la_ficha_con_los_datos_nuevos(world, status):
    await owner_page(world, status)
    await world.mode("live")
    await world.seed_queue(offer(1))
    await world.tick()
    async with world.session() as s:      # el panel enseña lo que se va a publicar, no la ficha vieja
        [row] = await ScheduledDealRepository(s).list_between(world.now, world.now + timedelta(hours=1))
        shown = ScheduledDealResponse.model_validate(row)
    assert (shown.short_description, shown.images) == ("Sonido claro", ["https://m.media-amazon.com/x.jpg"])
    world.amazon.offers["B0TEST0001"] = offer(1, price=69.0)
    await world.next_step()
    await world.publish()
    assert len(world.bot.to(MAIN)) == 1
    [deal] = await world.rows(Deal)
    assert (deal.slug, deal.status, deal.source, deal.title) == ("viejo", "active", "manual", "Sony Modelo1 Pro, producto 1")
    assert (deal.short_description, deal.coupon_code, float(deal.current_price)) == ("Sonido claro", None, 69.0)
    assert deal.published_at == world.now and deal.offer_end_reason is None
    [row] = await world.rows(ScheduledDeal)
    assert (row.status, row.origin, row.auto_data) == (ScheduledDealStatus.PUBLISHED, "auto", None)


async def test_si_el_dueno_edita_la_automatica_la_hace_suya_con_los_datos_nuevos(world):
    await owner_page(world, "expired")
    await world.mode("live")
    await world.seed_queue(offer(1))
    await world.tick()
    [row] = await world.rows(ScheduledDeal)
    async with world.session() as s:
        await world.schedule(s).update(row.id, {"short_description": "Retocada"})
        await s.commit()
    [deal] = await world.rows(Deal)
    assert (deal.status, deal.short_description, deal.title) == ("scheduled", "Retocada", "Sony Modelo1 Pro, producto 1")
    [row] = await world.rows(ScheduledDeal)
    assert (row.origin, row.auto_data) == ("manual", None)


async def test_el_dueno_programa_a_mano_la_ficha_que_tenia_reservada_una_automatica(world):
    before = await owner_page(world, "expired")
    await world.mode("live")
    await world.seed_queue(offer(1))
    await world.tick()
    await world.manual("B0TEST0001", world.now + timedelta(hours=2, minutes=4), deal_id=(await world.rows(Deal))[0].id)
    [row] = await world.rows(ScheduledDeal)
    assert (row.id, row.origin, row.status) == (before[1][0]["id"], "manual", ScheduledDealStatus.SCHEDULED)


@pytest.mark.parametrize("seller,sale", [
    (("OTRO", "Tienda nueva"), False), ((None, None), False), (("VENDEDOR", "Sony Oficial"), True),
    (("A1AT7YVPFBWXBL", "Amazon"), True),
])
@pytest.mark.parametrize("cuando", ["al preparar", "al publicar"])
async def test_si_cambia_el_vendedor_no_sale(world, seller, sale, cuando):
    await world.mode("live")
    await world.seed_queue(offer(1, seller_id="VENDEDOR"))
    if cuando == "al publicar":
        assert (await world.tick()).startswith("programado")
    world.amazon.offers["B0TEST0001"] = offer(1, seller_id=seller[0])
    if cuando == "al preparar":
        assert (await world.tick()).startswith("programado") is sale
    await world.next_step()
    await world.publish()
    assert len(world.bot.to(MAIN)) == sale
    if not sale:
        [candidate] = await world.rows(AutopilotCandidate)
        assert (candidate.status, candidate.discard_reason) == ("discarded", "cambio_de_vendedor")


# ── Lo manual manda ──────────────────────────────────────────────────────────

@pytest.mark.parametrize("mode", ["off", "test", "live"])
async def test_lo_manual_sale_igual_en_los_tres_modos(world, mode):
    await world.mode(mode)
    world.amazon.offers["B0MANUAL01"] = Offer(**{**offer(1).__dict__, "asin": "B0MANUAL01"})
    await world.manual("B0MANUAL01", world.now + timedelta(minutes=4))
    world.now = (world.now + timedelta(minutes=4))
    await world.publish()
    [caption] = world.bot.to(ADMIN)
    assert "🛒 https://www.amazon.es/dp/B0MANUAL01?tag=nuestro-21" in caption and "Ver en Amazon" not in caption
    assert world.bot.to(MAIN) == []
    [event] = world.published
    assert not event.automatic and event.channel_id == ADMIN
    [state] = await world.rows(AutopilotState)
    assert state.amazon_calls == 0


@pytest.mark.parametrize("kind", ["programado", "publicado"])
@pytest.mark.parametrize("same", ["asin", "padre", "titulo"])
async def test_no_sale_lo_que_el_dueno_ya_programo_o_publico(world, kind, same):
    """También en otra talla o color (mismo padre, o mismo título sin el color)."""
    await world.mode("live")
    mine = offer(1, title="Sony WH1000XM5 Pro, Azul", parent="B0PARENT01" if same == "padre" else None)
    asin = mine.asin if same == "asin" else "B0MANUAL01"
    world.amazon.offers["B0MANUAL01"] = Offer(**{**offer(9).__dict__, "asin": "B0MANUAL01",
                                                 "parent_asin": "B0PARENT01" if same == "padre" else None})
    title = "Sony WH1000XM5 Pro Negro" if same == "titulo" else "Otro nombre cualquiera del dueño"
    if kind == "programado":
        await world.manual(asin, world.now + timedelta(days=3, minutes=4), title=title)
    else:
        world.amazon.offers.setdefault(asin, mine)
        await world.manual(asin, world.now + timedelta(minutes=4), title=title)
        world.now += timedelta(minutes=4)
        await world.publish()
        assert len(world.bot.to(ADMIN)) == 1
        world.now += timedelta(days=5, minutes=-3)
    async with world.session() as s:     # en cola desde antes de que lo programara
        repo = AutopilotRepository(s)
        from app.modules.deal_autopilot.application.discover import candidate_values
        await repo.upsert_candidate(candidate_values(mine, TARGETS[0], "audio", 50), world.now)
        await s.commit()
    world.amazon.offers[mine.asin] = mine
    assert await world.tick() == "sin chollos que cumplan los filtros"
    assert world.bot.to(MAIN) == []


async def test_pasados_siete_dias_puede_volver(world):
    await world.mode("live")
    world.amazon.offers["B0TEST0001"] = offer(1)
    await world.manual("B0TEST0001", world.now + timedelta(minutes=4))
    world.now += timedelta(minutes=4)
    await world.publish()
    world.now += timedelta(days=7, minutes=2)
    await world.seed_queue(offer(1))
    assert (await world.tick()).startswith("programado")


async def test_el_dueno_programa_el_mismo_producto_con_la_automatica_ya_reservada(world):
    await world.mode("live")
    await world.seed_queue(offer(1))
    await world.tick()
    await world.manual("B0TEST0001", world.now + timedelta(hours=5, minutes=4))
    [row] = await world.rows(ScheduledDeal)
    assert row.origin == "manual"
    await world.next_step()
    await world.publish()
    assert world.bot.posts == []
    world.now += timedelta(minutes=1)
    await world.tick()
    [candidate] = await world.rows(AutopilotCandidate)
    assert (candidate.status, candidate.discard_reason) == ("discarded", "retirado_a_mano")


@pytest.mark.parametrize("variant", [False, True])
async def test_el_dueno_programa_mientras_el_worker_comprueba_el_precio(world, variant):
    """El caso más justo: entre la consulta a Amazon y el envío."""
    await world.mode("live")
    await world.seed_queue(offer(1, title="Sony WH1000XM5 Pro, Azul"))
    await world.tick()
    loop = asyncio.get_running_loop()
    asin = "B0MANUAL01" if variant else "B0TEST0001"

    requests = []

    def owner():
        # La petición del dueño queda esperando a que el worker suelte la fila.
        requests.append(asyncio.run_coroutine_threadsafe(
            world.manual(asin, world.now + timedelta(hours=5), title="Sony WH1000XM5 Pro Negro"), loop))
        # Con la máquina cargada puede tardar: se espera a verla, no un tiempo fijo.
        deadline = time.monotonic() + 30
        while not requests[0].done() and not asyncio.run_coroutine_threadsafe(world.waiting_for_a_lock(), loop).result():
            assert time.monotonic() < deadline, "la petición del dueño no ha llegado"
            time.sleep(0.05)

    world.amazon.on_preview = owner
    await world.next_step()
    await world.publish()
    await asyncio.wrap_future(requests[0])
    assert world.bot.posts == []
    [row] = await world.rows(ScheduledDeal)
    assert row.origin == "manual"


async def test_programar_el_mismo_producto_mientras_se_esta_enviando(world):
    await world.mode("live")
    await world.seed_queue(offer(1))
    await world.tick()
    async with world.session() as s:
        await s.execute(update(ScheduledDeal).values(claimed_at=datetime.now(timezone.utc)))
        await s.commit()
    [row] = await world.rows(ScheduledDeal)
    async with world.session() as s:
        repo, deals = ScheduledDealRepository(s), world.deals(s)
        with pytest.raises(ScheduledDealBeingSent):
            await ScheduleService(repo, deals, AutoScheduleCoordinator(repo, deals)).delete(row.id)


async def test_una_manual_cercana_aplaza_la_automatica(world):
    await world.mode("live")
    await world.seed_queue(offer(1))
    await world.manual("B0MANUAL01", world.now + timedelta(minutes=14))
    assert await world.tick() == "hay una manual cerca"
    # Y si la programa después de reservada la automática, esta se retira.
    async with world.session() as s:
        await s.execute(update(ScheduledDeal).values(scheduled_at=world.now + timedelta(hours=9)))
        await s.commit()
    assert (await world.tick()).startswith("programado")
    await world.manual("B0MANUAL02", world.now + timedelta(minutes=9), title="Otra cosa del dueño Z9")
    await world.next_step()
    await world.publish()
    assert world.bot.to(MAIN) == []
    [candidate] = await world.rows(AutopilotCandidate)
    assert candidate.status == "ready"


# ── Nunca dos veces ──────────────────────────────────────────────────────────

class Crash(BaseException):
    """Muerte del proceso: no la captura ningún `except Exception`."""


@pytest.mark.parametrize("auto", [True, False])
async def test_caida_generando_la_tarjeta_se_recupera_y_sale_una_vez(world, auto):
    if auto:
        await world.mode("live")
        await world.seed_queue(offer(1))
        await world.tick()
    else:
        world.amazon.offers["B0MANUAL01"] = Offer(**{**offer(1).__dict__, "asin": "B0MANUAL01"})
        await world.manual("B0MANUAL01", world.now + timedelta(minutes=4))
    await world.next_step()
    download = world.bot.download_image

    def die(url, deadline=None):
        raise Crash

    world.bot.download_image = die
    with pytest.raises(Crash):
        await world.publish()
    [row] = await world.rows(ScheduledDeal)
    assert (row.status, row.claimed_at) == (ScheduledDealStatus.SCHEDULED, None)
    world.bot.download_image = download
    for _ in range(2):
        world.now += timedelta(minutes=5)
        await world.publish()
    assert len(world.bot.to(MAIN if auto else ADMIN)) == 1 and len(world.published) == 1
    [deal] = await world.rows(Deal)
    assert deal.status == "active"


async def test_si_el_dueno_edita_mientras_se_genera_la_tarjeta_no_sale_la_version_vieja(world):
    world.amazon.offers["B0MANUAL01"] = Offer(**{**offer(1).__dict__, "asin": "B0MANUAL01"})
    row_id = await world.manual("B0MANUAL01", world.now + timedelta(minutes=4))
    await world.next_step()
    async with world.session() as s:
        worker = world.worker(s)
        claim = worker._claim

        async def edited_before_claim(*args):
            await s.commit()          # suelta la fila, como hace la reserva
            async with world.session() as other:
                await other.execute(update(ScheduledDeal).values(telegram_text="TEXTO NUEVO"))
                await other.commit()
            return await claim(*args)

        worker._claim = edited_before_claim
        await worker.process_due(world.now)
    assert world.bot.posts == [] and row_id
    world.now += timedelta(minutes=5)
    await world.publish()
    assert "TEXTO NUEVO" in world.bot.to(ADMIN)[0]


async def test_envio_sin_confirmar_de_una_ficha_reaprovechada_deja_la_web_al_dia(world):
    await owner_page(world, "expired")
    await world.mode("live")
    await world.seed_queue(offer(1))
    await world.tick()
    await world.next_step()

    def die():
        raise Crash

    world.bot.on_send = die
    with pytest.raises(Crash):
        await world.publish()
    async with world.session() as s:
        await s.execute(update(ScheduledDeal).values(claimed_at=world.now))
        await s.commit()
    world.now += timedelta(minutes=15)
    await world.publish()
    [deal] = await world.rows(Deal)
    assert (deal.status, deal.short_description) == ("active", "Sonido claro")


async def one_ready(world, auto):
    if auto:
        await world.mode("live")
        await world.seed_queue(offer(1))
        await world.tick()
    else:
        world.amazon.offers["B0MANUAL01"] = Offer(**{**offer(1).__dict__, "asin": "B0MANUAL01"})
        await world.manual("B0MANUAL01", world.now + timedelta(minutes=4))
    await world.next_step()


@pytest.mark.parametrize("auto", [True, False])
async def test_caida_a_mitad_del_envio_no_se_repite(world, auto):
    await one_ready(world, auto)

    sends = []

    def die():
        sends.append(1)
        raise Crash

    world.bot.on_send = die
    with pytest.raises(Crash):
        await world.publish()
    world.bot.on_send = None
    # El reloj de la reserva es el real; se adelanta al del escenario.
    async with world.session() as s:
        await s.execute(update(ScheduledDeal).values(claimed_at=world.now))
        await s.commit()
    for minutes in (5, 5, 5, 60):
        world.now += timedelta(minutes=minutes)
        await world.publish()
    assert sends == [1] and world.bot.posts == [] and world.published == []
    [row] = await world.rows(ScheduledDeal)
    # Una del dueño no cuenta como publicada si no consta que saliera.
    status = ScheduledDealStatus.PUBLISHED if auto else ScheduledDealStatus.ERROR
    assert (row.status, row.cancellation_reason) == (status, UNCONFIRMED)
    # Nadie se queda sin saberlo, tampoco si es automática.
    [doubt] = await world.rows(TelegramRelay)
    assert (doubt.title, doubt.source, doubt.state) == (row.title, "auto" if auto else "scheduled", "sin_confirmar")
    assert doubt.key == f"s-{row.id}-{int(row.claimed_at.timestamp() * 1000)}"


async def test_una_que_no_se_puede_cerrar_avisa_una_vez_y_no_bloquea_a_las_demas(world):
    await owner_page(world, "active")
    await world.mode("live")
    await world.seed_queue(offer(1))
    await world.tick()
    [auto] = await world.rows(ScheduledDeal)
    await world.manual("B0MANUAL01", world.now + timedelta(minutes=4))
    # Las dos cayeron a mitad de envío; los datos de la automática no se pueden aplicar.
    async with world.session() as s:
        broken = {**auto.auto_data, "deal": {**auto.auto_data["deal"], "category_id": str(uuid.uuid4())}}
        await s.execute(update(ScheduledDeal).values(claimed_at=world.now))
        await s.execute(update(ScheduledDeal).where(ScheduledDeal.id == auto.id).values(auto_data=broken))
        await s.commit()
    for _ in range(3):
        world.now += timedelta(minutes=15)
        await world.publish()
    status = {row.origin: row.status for row in await world.rows(ScheduledDeal)}
    assert status == {"auto": ScheduledDealStatus.SCHEDULED, "manual": ScheduledDealStatus.ERROR}
    assert world.bot.posts == []
    assert len([text for _, text in world.bot.notices if auto.title in text]) == 1
    assert len(world.bot.notices) == 1
    assert [d.source for d in await world.rows(TelegramRelay)] == ["scheduled"]


@pytest.mark.parametrize("auto", [True, False])
async def test_un_envio_dudoso_queda_apuntado_con_la_publicacion(world, auto):
    world.bot.last_delivery_unknown = True
    await one_ready(world, auto)
    await world.publish()
    [row] = await world.rows(ScheduledDeal)
    [doubt] = await world.rows(TelegramRelay)
    channel = MAIN if auto else ADMIN
    assert row.status == (ScheduledDealStatus.PUBLISHED if auto else ScheduledDealStatus.SCHEDULED)
    assert row.cancellation_reason == (None if auto else publication_worker.CHECKING) and len(world.bot.to(channel)) == 1
    assert (doubt.title, doubt.source, doubt.channel_id) == (row.title, "auto" if auto else "scheduled", channel)
    assert world.bot.notices == []


async def test_si_ya_habia_salido_por_otro_lado_no_es_un_error(world, monkeypatch):
    await one_ready(world, auto=False)
    conflicts = [TelegramPublicationInProgress(), TelegramAlreadyPublished()]

    async def deliver(self, *args):
        raise conflicts.pop(0)

    monkeypatch.setattr(ScheduledPublicationWorker, "_deliver", deliver)
    await world.publish()
    [row] = await world.rows(ScheduledDeal)
    assert (row.status, row.claimed_at) == (ScheduledDealStatus.SCHEDULED, None)
    await world.publish()
    [row] = await world.rows(ScheduledDeal)
    assert (row.status, row.cancellation_reason) == (
        ScheduledDealStatus.PUBLISHED, publication_worker.ALREADY_PUBLISHED)
    [deal] = await world.rows(Deal)
    assert deal.status == "active" and deal.published_at is not None
    assert world.bot.posts == world.bot.notices == world.published == [] and await world.count(TelegramRelay) == 0


async def test_rechazada_por_telegram_sin_poder_guardarlo_no_acaba_como_publicada(world):
    """Falla Telegram y, al anotarlo, también la BD: consta que no salió."""
    await world.mode("live")
    await world.seed_queue(offer(1))
    await world.tick()
    await world.next_step()
    world.bot.ok = False
    async with world.session() as s:
        await s.execute(text(
            "CREATE FUNCTION it_rechaza() RETURNS trigger LANGUAGE plpgsql AS "
            "$$ BEGIN RAISE EXCEPTION 'it_fallo_simulado'; END $$"
        ))
        await s.execute(text(
            "CREATE TRIGGER it_rechaza BEFORE UPDATE OR DELETE ON scheduled_deals FOR EACH ROW "
            "WHEN (OLD.claimed_at IS NOT NULL) EXECUTE FUNCTION it_rechaza()"
        ))
        await s.commit()
    await world.publish()
    [row] = await world.rows(ScheduledDeal)
    assert row.status == ScheduledDealStatus.SCHEDULED and row.claimed_at is not None
    async with world.session() as s:
        await s.execute(text("DROP TRIGGER it_rechaza ON scheduled_deals"))
        await s.commit()

    world.now += timedelta(minutes=15)
    await world.publish()
    assert await world.count(ScheduledDeal) == 0 and await world.count(Deal) == 0
    assert world.bot.posts == [] and world.published == []


async def test_caida_antes_de_enviar_no_pierde_ni_repite(world):
    await world.mode("live")
    await world.seed_queue(offer(1))
    await world.tick()
    await world.next_step()

    def die():
        raise Crash

    world.amazon.on_preview = die
    with pytest.raises(Crash):
        await world.publish()
    world.amazon.on_preview = None
    world.now += timedelta(minutes=5)
    await world.publish()
    await world.publish()
    assert len(world.bot.to(MAIN)) == 1


async def test_dos_workers_a_la_vez_publican_una_vez(world, monkeypatch):
    # La reserva guarda la hora real y el reloj de la prueba va por mañana: sin esto, el segundo
    # worker la tomaría por un envío a medias de hace horas y la cerraría durante el envío.
    monkeypatch.setattr(publication_worker, "UNCONFIRMED_AFTER", timedelta(days=3))
    await world.mode("live")
    await world.seed_queue(offer(1))
    await world.tick()
    await world.next_step()
    await asyncio.gather(world.publish(), world.publish(), world.publish())
    assert len(world.bot.to(MAIN)) == 1 and len(world.published) == 1


async def test_dos_preparadores_a_la_vez_programan_uno(world):
    await world.mode("live")
    await world.seed_queue(offer(1), offer(2))
    await asyncio.gather(world.tick(), world.tick())
    assert await world.count(ScheduledDeal) == 1


async def test_fallo_en_una_red_no_repite_en_las_demas(world):
    """Telegram y la web hechos; Facebook falla, se reintenta solo ella y sale una vez."""
    await world.mode("live")
    events.subscribe(events.DealPostPublished, lambda e: queue_facebook_post(
        e.session, world.settings, deal_id=e.deal_id, telegram_text=e.text, card=e.card, image_url=e.image_url,
        automatic=e.automatic, now=world.now))
    await world.seed_queue(offer(1))
    await world.tick()
    await world.next_step()
    await world.publish()

    class Graph:
        calls, fail = 0, True

        def __init__(self, *_):
            pass

        def page_access(self, page_id):
            return type("P", (), {"access_token": "p"})()

        def publish_photo(self, *_):
            from app.modules.facebook.infrastructure.graph_client import FacebookApiError
            Graph.calls += 1
            if Graph.fail:
                raise FacebookApiError("temporal")
            return "ref"

    async def facebook():
        async with world.session() as s:
            await FacebookPublisher(s, FacebookRepository(s), world.settings, client_factory=Graph).run(world.now)
    async with world.session() as s:
        await s.execute(update(FacebookPost).values(created_at=world.now))
        await s.commit()
    await facebook()
    Graph.fail = False
    await facebook()
    await facebook()
    await world.publish()
    [post] = await world.rows(FacebookPost)
    assert post.status == "published" and Graph.calls == 2
    assert len(world.bot.to(MAIN)) == 1


async def test_caida_publicando_en_una_red_no_se_repite(world):
    async with world.session() as s:
        s.add(FacebookPost(message="x", image=b"i", created_at=world.now, sending_at=world.now))
        await s.commit()
    calls = []

    class Graph:
        def __init__(self, *_):
            pass

        def page_access(self, page_id):
            return type("P", (), {"access_token": "p"})()

        def publish_photo(self, *_):
            calls.append(1)

    for minutes in (3, 10, 5):
        world.now += timedelta(minutes=minutes)
        async with world.session() as s:
            await FacebookPublisher(s, FacebookRepository(s), world.settings, client_factory=Graph).run(world.now)
    [post] = await world.rows(FacebookPost)
    assert calls == [] and post.status == "published" and len(world.alerts) == 1


# ── Prueba ───────────────────────────────────────────────────────────────────

async def test_modo_prueba_solo_envia_a_admin_y_no_cuenta_como_publicado(world):
    await world.mode("test")
    await world.seed_queue(offer(1), offer(2))
    assert (await world.tick()).startswith("prueba enviada")
    assert await world.tick() == "todavía no toca"
    world.now += timedelta(minutes=30)
    await world.tick()
    world.now += timedelta(minutes=30)
    assert await world.tick() == "sin chollos que cumplan los filtros"
    await world.publish()
    assert len(world.bot.to(ADMIN)) == 2 and world.bot.to(MAIN) == []
    assert all("🛒 Ver en Amazon" in caption for caption in world.bot.to(ADMIN))
    assert [chat for chat, _ in world.bot.notices] == [ADMIN]
    assert [await world.count(m) for m in (Deal, ScheduledDeal, TelegramPublication, FacebookPost)] == [0] * 4
    assert world.published == []

    # El dueño pasa las muestras al canal principal: en marcha no se repiten.
    await world.mode("live")
    assert await world.tick() == "sin chollos que cumplan los filtros"
    # A los siete días ya pueden volver a salir.
    async with world.session() as s:
        await s.execute(update(AutopilotCandidate).values(tested_at=world.now - timedelta(days=7, minutes=1)))
        await AutopilotRepository(s).look_again()
        await s.commit()
    assert (await world.tick()).startswith("programado")
    await world.next_step()
    await world.publish()
    assert len(world.bot.to(MAIN)) == 1


async def variety_queue(world):
    """Tres monitores Lenovo, el mismo móvil en dos colores y unos auriculares."""
    by_key = {t.key: t for t in TARGETS}
    found = {
        "monitor-gaming": [offer(n, brand="Lenovo", title=f"Lenovo Legion {n}, monitor", price=60.0) for n in (1, 2, 3)],
        "smartphone": [offer(n, brand="Xiaomi", title=f"POCO C95 Pro, color {n}", parent="B0POCOPADR", price=55.0)
                       for n in (4, 5)],
        "auriculares-anc": [offer(6, brand="JBL", title="JBL Wave Beam 2, auriculares", price=75.0)],
    }
    async with world.session() as s:
        await AutopilotRepository(s).update_state(target_cursor=0)
        await s.commit()
    for key, offers in found.items():
        assert key in by_key
        world.amazon.pages[key] = offers
        world.amazon.offers |= {o.asin: o for o in offers}
    await world.discover()
    world.amazon.pages.clear()


async def shown(world, mode, ticks):
    """Títulos que salen con esa cola, dejando pasar una hora entre pasos."""
    await world.mode(mode, test_sent=0, last_test_at=None)
    for _ in range(ticks):
        await world.tick()
        await world.next_step()
        await world.publish()
        world.now += timedelta(minutes=56)
    return [caption.splitlines()[0] for caption in world.bot.to(MAIN if mode == "live" else ADMIN)]


@pytest.mark.parametrize("mode", ["test", "live"])
async def test_los_dos_modos_alternan_y_no_repiten_variantes_ni_casi_iguales(world, mode):
    await world.mode(mode)
    await variety_queue(world)
    titles = await shown(world, mode, 5)
    assert len(titles) == 3
    assert [next(b for b in ("POCO", "Lenovo", "JBL") if b in t) for t in titles] == ["POCO", "Lenovo", "JBL"]


async def test_la_prueba_cuenta_lo_ya_ensenado_en_otra_activacion(world):
    await world.mode("test")
    await variety_queue(world)
    first = await shown(world, "test", 1)
    await world.mode("off")
    assert "POCO" in first[0]
    assert ["POCO" in t for t in await shown(world, "test", 3)] == [True, False, False]


async def test_pasadas_24_horas_puede_salir_otro_de_la_misma_marca_y_tipo(world):
    await world.mode("live")
    await world.seed_queue(offer(1, brand="Lenovo", title="Lenovo Legion 1, uno"))
    assert (await world.tick()).startswith("programado")
    await world.next_step()
    await world.publish()
    world.now += timedelta(hours=1)
    target = TARGETS[0].key
    world.amazon.pages[target] = [offer(2, brand="Lenovo", title="Lenovo Legion 2, dos")]
    world.amazon.offers["B0TEST0002"] = world.amazon.pages[target][0]

    async def search_and_tick():
        async with world.session() as s:
            await AutopilotRepository(s).update_state(target_cursor=0)
            await s.commit()
        await world.discover()
        return await world.tick()

    assert await search_and_tick() == "sin chollos que cumplan los filtros"
    [waiting] = await world.rows(AutopilotCandidate, asin="B0TEST0002")
    assert waiting.status == "ready"                       # espera, no se descarta
    world.now += timedelta(hours=23)
    assert (await search_and_tick()).startswith("programado")


@pytest.mark.parametrize("hours", [-5, 5, -30, 30])
@pytest.mark.parametrize("mode", ["test", "live"])
async def test_lo_manual_cuenta_antes_y_despues_y_nunca_se_bloquea(world, mode, hours):
    await world.mode(mode)
    await world.seed_queue(offer(1, brand="JBL", title="JBL Wave 1, auriculares"))
    async with world.session() as s:
        sub = (await s.execute(select(Category.id).where(Category.slug == "auriculares"))).scalar_one()
    moment = world.now + timedelta(hours=hours, minutes=4)
    row = await world.manual("B0MANUAL01", world.now + timedelta(minutes=4), title="JBL Tune del dueño", brand="JBL",
                             subcategory_id=str(sub))
    if hours < 0:
        world.amazon.offers["B0MANUAL01"] = offer(1)
        await world.publish(world.now + timedelta(minutes=4))
    async with world.session() as s:                       # el servicio no deja programar en el pasado
        await s.execute(update(ScheduledDeal).where(ScheduledDeal.id == row).values(scheduled_at=moment))
        if hours < 0:
            await s.execute(update(TelegramPublication).values(sent_at=moment))
            await s.execute(update(Deal).where(Deal.external_id == "B0MANUAL01").values(published_at=moment))
        await s.commit()
    result = await world.tick()
    if abs(hours) < 24:
        assert result == "sin chollos que cumplan los filtros"
    else:
        assert result.startswith("prueba enviada" if mode == "test" else "programado")
    [manual] = await world.rows(ScheduledDeal, origin="manual")
    assert manual.status == (ScheduledDealStatus.PUBLISHED if hours < 0 else ScheduledDealStatus.SCHEDULED)


async def test_si_el_dueno_programa_uno_casi_igual_en_el_ultimo_momento_la_automatica_espera(world):
    await world.mode("live")
    await world.seed_queue(offer(1, brand="JBL", title="JBL Wave 1, auriculares"))
    assert (await world.tick()).startswith("programado")
    async with world.session() as s:
        sub = (await s.execute(select(Category.id).where(Category.slug == "auriculares-bluetooth"))).scalar_one()
    await world.manual("B0MANUAL01", world.now + timedelta(hours=6, minutes=4), title="JBL Tune del dueño", brand="JBL",
                       subcategory_id=str(sub))
    await world.next_step()
    await world.publish()
    assert world.bot.to(MAIN) == []
    [candidate] = await world.rows(AutopilotCandidate)
    [left] = await world.rows(ScheduledDeal)
    assert candidate.status == "ready" and left.origin == "manual"


async def test_si_la_ia_lo_pone_en_otra_categoria_tambien_cuenta(world):
    await world.mode("live")
    await world.seed_queue(offer(1, brand="JBL", title="JBL Wave 1, auriculares"))
    async with world.session() as s:
        speakers = (await s.execute(select(Category).where(Category.slug == "altavoces"))).scalar_one()
    await world.manual("B0MANUAL01", world.now + timedelta(hours=6, minutes=4), title="JBL Go del dueño", brand="JBL",
                       subcategory_id=str(speakers.id))

    async def write(offer, title, target, nodes):
        return {"title": title, "telegram": "Suena bien.", "short": "Claro", "long": "• Bueno", "tags": [],
                "category_id": str(speakers.parent_id), "subcategory_id": str(speakers.id)}

    world.writer.write = write
    assert await world.tick() == "ninguno sigue siendo buena oferta"
    assert await world.tick() == "sin chollos que cumplan los filtros"


@pytest.mark.parametrize("mode", ["test", "live"])
async def test_una_marca_con_mas_de_80_en_cola_no_tapa_a_las_demas(world, mode):
    await world.mode(mode)
    async with world.session() as s:
        repo = AutopilotRepository(s)
        for n in range(1, 107):
            lenovo = n <= 101
            o = offer(n, brand="Lenovo" if lenovo else "Sony",
                      title=f"Lenovo Legion {n}, monitor" if lenovo else f"Sony Alpha {n}, cámara")
            world.amazon.offers[o.asin] = o
            await repo.upsert_candidate(dict(
                asin=o.asin, title_keys=[f"clave{n}"], title=o.raw_title, raw_title=o.raw_title, brand=o.brand,
                target="monitor-gaming" if lenovo else "camara", family="pc" if lenovo else "hogar", price=70,
                previous_price=100, discount_pct=30, score=90 if lenovo else 50, seller_id=o.seller_id,
            ), world.now)
        await s.commit()
    titles = await shown(world, mode, 4)
    assert ["Lenovo" in t for t in titles] == [True, False]


async def test_lo_que_reactiva_la_revision_diaria_no_cuenta_como_publicado(world):
    await world.mode("live")
    await world.seed_queue(offer(1, brand="JBL", title="JBL Wave 1, auriculares"))
    async with world.session() as s:
        sub = (await s.execute(select(Category.id).where(Category.slug == "auriculares"))).scalar_one()
    row = await world.manual("B0MANUAL01", world.now + timedelta(hours=1, minutes=4), title="JBL Tune del dueño",
                             brand="JBL", subcategory_id=str(sub))
    async with world.session() as s:                       # publicada hace tiempo y ahora sin oferta
        await s.execute(delete(ScheduledDeal).where(ScheduledDeal.id == row))
        await s.execute(update(Deal).values(
            status="expired", offer_end_reason="price_increase", offer_price=70,
            published_at=world.now - timedelta(days=20),
        ))
        await s.commit()
    async with world.session() as s:
        catalog = CatalogRepository(s)
        [(listing, deal)] = await catalog.get_checkable()
        check = ListingCheck(listing, deal, Observation(True, True, Decimal("70"), Decimal("100"), 30))
        await PriceCheckHandler(None, catalog).apply([check], {}, world.now - timedelta(hours=3))
        await s.commit()
    [deal] = await world.rows(Deal)
    assert (deal.status, deal.published_at) == ("active", world.now - timedelta(hours=3))
    assert (await world.tick()).startswith("programado")

    # Si el dueño la publica de verdad, sí cuenta.
    async with world.session() as s:
        repo = AutopilotRepository(s)
        around = (world.now - timedelta(hours=6), world.now)
        assert await repo.kinds_around(*around) == []
        await s.execute(update(Deal).where(Deal.id == deal.id).values(published_at=world.now - timedelta(hours=2)))
        assert [k.brand for k in await repo.kinds_around(*around)] == ["JBL"]


async def test_un_casi_igual_justo_24_horas_despues_no_quita_el_hueco(world):
    await world.mode("live")
    await world.seed_queue(offer(1, brand="JBL", title="JBL Wave 1, auriculares"))
    async with world.session() as s:
        sub = (await s.execute(select(Category.id).where(Category.slug == "auriculares"))).scalar_one()
    slot = (world.now + timedelta(minutes=4)).replace(second=0)
    await world.manual("B0MANUAL01", slot + timedelta(hours=24), title="JBL Tune del dueño", brand="JBL",
                       subcategory_id=str(sub))
    assert (await world.tick()).startswith("programado")
    await world.next_step()
    assert world.now > slot                                # se envía unos segundos después de su hora
    await world.publish()
    assert len(world.bot.to(MAIN)) == 1


async def test_sin_la_regla_salen_seguidos(world):
    world.settings.autopilot_similar_hours = 0
    await world.mode("live")
    await variety_queue(world)
    assert len(await shown(world, "live", 6)) == 5


# ── No repetir tipo de producto con la publicación de al lado ───────────────

async def headphones_and_monitor(world):
    """Los auriculares JBL puntúan más que el monitor Lenovo."""
    await world.seed_queue(
        offer(1, brand="JBL", title="JBL Wave 1, auriculares", price=60.0),
        offer(2, brand="Lenovo", title="Lenovo Legion 2, monitor", price=75.0),
    )


async def owners_headphones(world, *, minutes: int, family: str = "audio", subcategory: str = "auriculares"):
    """Unos auriculares del dueño, de otra marca, dentro de esos minutos."""
    async with world.session() as s:
        ids = dict((await s.execute(select(Category.slug, Category.id))).tuples().all())
    return await world.manual(
        "B0MANUAL01", world.now + timedelta(minutes=minutes), title="Bose del dueño, auriculares", brand="Bose",
        category_id=str(ids[family]), subcategory_id=str(ids[subcategory]),
    )


async def chosen(world, mode) -> str | None:
    """El producto que elige una pasada, en marcha o en prueba."""
    await world.tick()
    if mode == "test":
        return next((b for b in ("JBL", "Lenovo") for caption in world.bot.to(ADMIN)[-1:] if b in caption), None)
    rows = await world.rows(ScheduledDeal, origin="auto", status=ScheduledDealStatus.SCHEDULED)
    return rows[0].title.split()[0] if rows else None


@pytest.mark.parametrize("mode", ["test", "live"])
@pytest.mark.parametrize("minutes,family,expected", [
    (None, None, "JBL"),
    (29, "audio", "Lenovo"),
    (29, "hogar", "Lenovo"),                               # mismo tipo aunque la ficha esté en otra categoría
    (239, "audio", "JBL"),                                 # antes de esa manual cabe otra automática
])
async def test_evita_el_tipo_de_la_manual_que_sale_justo_despues(world, mode, minutes, family, expected):
    await world.mode(mode)
    await headphones_and_monitor(world)
    if minutes:
        row = await owners_headphones(world, minutes=minutes, family=family)
        [before] = await world.rows(ScheduledDeal, id=row)
    assert await chosen(world, mode) == expected
    if minutes:                                            # lo del dueño, intacto
        [after] = await world.rows(ScheduledDeal, id=row)
        assert (after.scheduled_at, after.status) == (before.scheduled_at, before.status)


@pytest.mark.parametrize("mode", ["test", "live"])
async def test_sin_alternativa_sale_aunque_repita_tipo_con_la_manual_siguiente(world, mode):
    await world.mode(mode)
    await world.seed_queue(offer(1, brand="JBL", title="JBL Wave 1, auriculares"))
    await owners_headphones(world, minutes=29)
    assert await chosen(world, mode) == "JBL"


@pytest.mark.parametrize("mode", ["test", "live"])
async def test_evita_el_tipo_de_la_ultima_aunque_su_ficha_sea_de_otra_familia(world, mode):
    await world.mode(mode)
    await headphones_and_monitor(world)
    await owners_headphones(world, minutes=4, family="hogar")
    world.amazon.offers["B0MANUAL01"] = offer(9)
    await world.publish(world.now + timedelta(minutes=5))
    sent = len(world.bot.to(ADMIN))
    assert sent == 1
    world.now += timedelta(minutes=66)
    assert await chosen(world, mode) == "Lenovo"


@pytest.mark.parametrize("mode", ["test", "live"])
@pytest.mark.parametrize("alternative,expected", [
    ("buena", "Lenovo"), ("ninguna", "JBL"),
    # La alternativa falla en la misma pasada: sale el primero, sin perder el hueco.
    ("agotada", "JBL"), ("cambia", "JBL"), ("ya_repetia", "JBL"),
])
async def test_si_los_textos_lo_ponen_en_el_tipo_de_al_lado_prefiere_otro(world, mode, alternative, expected):
    await world.mode(mode)
    # Se buscó un teclado, pero la IA dice que son auriculares.
    await world.seed_queue(*[
        offer(1, brand="JBL", title="JBL Wave 1, producto", price=60.0),
        offer(2, brand="Lenovo", title="Lenovo Legion 2, monitor", price=75.0),
    ][:1 if alternative == "ninguna" else 2])
    async with world.session() as s:
        await s.execute(update(AutopilotCandidate).where(AutopilotCandidate.brand == "JBL").values(target="teclado-mecanico", family="pc", score=99))
        if alternative == "ya_repetia":                    # y un tercero que ya se sabía que repite
            await AutopilotRepository(s).upsert_candidate(dict(
                asin="B0TEST0003", title_keys=["clave3"], title="Sony 3", raw_title="Sony 3, auriculares", brand="Sony",
                target="auriculares-anc", family="audio", price=70, previous_price=100, discount_pct=30, score=98,
                seller_id=AMAZON_ES_MERCHANT_ID,
            ), world.now)
            world.amazon.offers["B0TEST0003"] = offer(3, title="Sony 3, auriculares")
        headphones = (await s.execute(select(Category).where(Category.slug == "auriculares-bluetooth"))).scalar_one()
        await s.commit()
    if alternative in ("agotada", "ya_repetia"):
        world.amazon.offers.pop("B0TEST0002")
    write, written = world.writer.write, []

    async def as_headphones(offer, title, target, nodes):
        written.append(title.split()[0])
        copy = await write(offer, title, target, nodes)
        if "JBL" in title or alternative == "cambia":
            copy |= {"category_id": str(headphones.parent_id), "subcategory_id": str(headphones.id)}
        return copy

    world.writer.write = as_headphones
    await owners_headphones(world, minutes=19)            # en la pasada siguiente ya chocaría con ella
    assert await chosen(world, mode) == expected
    assert written == (["JBL", "Lenovo"] if alternative in ("buena", "cambia") else ["JBL"])


async def test_modo_prueba_tope_por_activacion_y_canal_obligatorio(world):
    world.settings.autopilot_test_max_posts = 1
    await world.mode("test")
    await world.seed_queue(offer(1), offer(2))
    await world.tick()
    world.now += timedelta(hours=1)
    assert await world.tick() == "pruebas de esta activación completadas"
    await world.mode("test", test_sent=0, last_test_at=None)
    world.settings.telegram_admin_channel_id = MAIN
    assert await world.tick() == "sin canal Admin"
    assert len(world.bot.posts) == 1


# ── Amazon, IA y salud ───────────────────────────────────────────────────────

async def test_429_lo_automatico_retrocede_y_lo_manual_sigue(world):
    await world.mode("live")
    await world.seed_queue(offer(1))
    world.amazon.error = ProductProviderBusyError("429", rate_limited=True)
    assert await world.tick() == "fallo"
    [state] = await world.rows(AutopilotState)
    assert state.amazon_backoff_until == world.now + timedelta(minutes=10)
    world.amazon.error = None
    world.amazon.calls.clear()
    world.now += timedelta(minutes=5)
    await world.tick()
    await world.discover()
    assert world.amazon.calls == []
    world.amazon.offers["B0MANUAL01"] = Offer(**{**offer(1).__dict__, "asin": "B0MANUAL01"})
    await world.manual("B0MANUAL01", world.now + timedelta(minutes=4))
    world.now += timedelta(minutes=4)
    await world.publish()
    assert len(world.bot.to(ADMIN)) == 1
    # El segundo 429 seguido dobla la espera.
    world.now += timedelta(minutes=2)
    world.amazon.error = ProductProviderBusyError("429", rate_limited=True)
    await world.discover()
    [state] = await world.rows(AutopilotState)
    assert state.amazon_backoff_until == world.now + timedelta(minutes=20)


async def test_tope_diario_de_amazon_y_reinicio_a_medianoche(world):
    world.settings.autopilot_amazon_daily_limit = 3
    await world.mode("live")
    async with world.session() as s:
        repo = AutopilotRepository(s)
        assert [await repo.take_amazon_call(3, world.now) for _ in range(5)] == [True] * 3 + [False] * 2
        assert await repo.take_amazon_call(3, next_day_at(23, 59)) is False
        assert await repo.take_amazon_call(3, next_day_at(23, 59) + timedelta(minutes=2)) is True
        await s.commit()


async def test_un_solo_aviso_si_lleva_parado_y_otro_si_vuelve_a_pasar(world):
    await world.mode("live")
    await world.seed_queue(offer(1))
    world.writer.error = AIUnavailable("sin saldo")
    for _ in range(30):
        await world.tick()
        world.now += timedelta(minutes=5)
        if _ % 6 == 0:
            await world.discover()
    assert len(world.alerts) == 1 and "sin saldo" in world.alerts[0]
    assert world.bot.posts == [] and await world.count(ScheduledDeal) == 0
    world.writer.error = None
    await world.seed_queue(offer(1))
    await world.tick()
    world.now += timedelta(minutes=4)
    await world.publish()
    world.now += timedelta(minutes=1)
    await world.tick()
    [state] = await world.rows(AutopilotState)
    assert state.failing_since is None and state.incident_alerted_at is None


async def rest_until(world, moment):
    """Pasan las horas, con las búsquedas al día y la cola fresca."""
    world.now = moment
    async with world.session() as s:
        await s.execute(update(AutopilotCandidate).values(last_seen_at=world.now))
        await s.execute(update(AutopilotState).values(last_discovery_at=world.now))
        await s.commit()


async def test_un_fallo_suelto_por_la_noche_no_avisa_por_la_manana(world):
    await world.mode("live")
    await world.seed_queue(offer(1), offer(2), offer(3))
    await rest_until(world, next_day_at(23, 46))
    world.amazon.error = ProductProviderBusyError("un 503 suelto")
    assert await world.tick() == "fallo"
    await rest_until(world, next_day_at(8, 1) + timedelta(days=1))
    assert await world.tick() == "fallo"          # dos fallos sueltos no son una noche entera parado
    assert world.alerts == []
    world.amazon.error = None
    world.now += timedelta(minutes=5)
    assert (await world.tick()).startswith("programado")
    assert world.alerts == []
    [state] = await world.rows(AutopilotState)
    assert state.failing_since is None            # volver a programar borra el fallo


async def test_telegram_caido_avisa_aunque_se_siga_pudiendo_programar(world):
    await world.mode("live")
    await world.seed_queue(*(offer(n) for n in range(1, 7)))
    world.bot.ok = False
    for step in range(26):
        await world.tick()
        world.now += timedelta(minutes=4)
        await world.publish()
        world.now += timedelta(minutes=1)
    assert len(world.alerts) == 1 and "Telegram" in world.alerts[0]


async def test_sin_nada_que_publicar_no_se_recarga_la_cola(world, monkeypatch):
    loads = []

    def count(name):
        load = getattr(AutopilotRepository, name)

        async def counted(self, *args, **kwargs):
            loads.append(name)
            return await load(self, *args, **kwargs)

        monkeypatch.setattr(AutopilotRepository, name, counted)

    count("ready_groups")
    count("ready_candidates")
    await world.mode("live")
    await world.seed_queue(offer(1), offer(2))
    await world.tick()
    await world.next_step()
    await world.publish()
    loads.clear()
    world.now += timedelta(minutes=1)
    for _ in range(11):                           # 55 min hasta el siguiente hueco de 60
        assert await world.tick() == "todavía no toca"
        world.now += timedelta(minutes=5)
    assert loads == []
    # Una búsqueda nueva sí obliga a mirar: puede tocar acelerar.
    world.now -= timedelta(minutes=30)
    await world.seed_queue(*(offer(n) for n in range(2, 26)))
    world.now += timedelta(minutes=5)
    assert (await world.tick()).startswith("programado")
    assert loads == ["ready_groups", "ready_candidates"]


async def test_con_la_cola_vacia_no_se_vuelve_a_mirar_hasta_la_siguiente_busqueda(world, monkeypatch):
    taken = []
    load = AutopilotRepository.taken_products

    async def counted(self, *args, **kwargs):
        taken.append(1)
        return await load(self, *args, **kwargs)

    await world.mode("live")
    await world.seed_queue(offer(1, price=95.0))
    monkeypatch.setattr(AutopilotRepository, "taken_products", counted)
    for _ in range(5):
        assert await world.tick() == "sin chollos que cumplan los filtros"
        world.now += timedelta(minutes=5)
    assert taken == []


async def test_la_api_avisa_una_vez_si_el_scheduler_deja_de_dar_senales(world):
    await world.mode("live")
    async with world.session() as s:
        repo = AutopilotRepository(s)
        assert not await health.check_heartbeat(repo, world.now + timedelta(minutes=29))
        assert await health.check_heartbeat(repo, world.now + timedelta(minutes=31))
        assert not await health.check_heartbeat(repo, world.now + timedelta(minutes=36))
    await world.mode("off", incident_alerted_at=None)
    async with world.session() as s:
        assert not await health.check_heartbeat(AutopilotRepository(s), world.now + timedelta(hours=5))
    assert len(world.alerts) == 1


async def test_si_la_ia_tarda_se_publica_en_el_siguiente_hueco(world):
    await world.mode("live")
    await world.seed_queue(offer(1))
    late = world.now + timedelta(minutes=4)
    assert await world.tick(clock=lambda: late) == "preparado para el siguiente hueco"
    world.now += timedelta(minutes=5)
    assert (await world.tick()).startswith("programado")
    assert world.writer.calls == 1


async def test_historial_un_precio_por_dia(world):
    await world.mode("test")
    for days, price in ((0, 70.0), (0, 72.0), (1, 60.0)):
        world.now = next_day_at(10, 1) + timedelta(days=days)
        await world.seed_queue(offer(1, price=price))
    [product] = await world.rows(AutopilotProduct)
    assert (product.seen_days, product.min_price, product.max_price, product.sum_price) == (
        2, Decimal("60.00"), Decimal("72.00"), Decimal("130.00"))


# ── Panel ────────────────────────────────────────────────────────────────────

async def test_estado_y_marcas_del_panel(world):
    from app.modules.deal_autopilot.api.schemas import AutopilotStatus
    from app.modules.deal_autopilot.application.admin_service import AutopilotAdminService, AutopilotNotReadyError

    world.settings.amazon_client_id = world.settings.amazon_client_secret = world.settings.openai_api_key = "x"
    async with world.session() as s:
        service = AutopilotAdminService(AutopilotRepository(s), world.settings)
        assert AutopilotStatus.model_validate(await service.status(world.now)).mode == "off"
        await service.set_mode("test", AUTHOR, world.now)
        await s.commit()
    await world.seed_queue(offer(1), offer(2, brand="MarcaNueva"))
    async with world.session() as s:
        service = AutopilotAdminService(AutopilotRepository(s), world.settings)
        status = AutopilotStatus.model_validate(await service.status(world.now))
        assert (status.mode, status.queue_size, status.queue[0].asin) == ("test", 1, "B0TEST0001")
        assert status.filters.filters[0].reason == "marca_no_admitida" and not status.custom_brands
        await service.set_brands(["MarcaNueva*"])
        await s.commit()
    await world.seed_queue(offer(1), offer(2, brand="MarcaNueva"))
    async with world.session() as s:
        service = AutopilotAdminService(AutopilotRepository(s), world.settings)
        status = AutopilotStatus.model_validate(await service.status(world.now))
        assert [q.asin for q in status.queue] == ["B0TEST0002"] and status.brands == ["MarcaNueva*"]
        await service.set_brands(None)
        assert not (await service.status(world.now))["custom_brands"]
        world.settings.openai_api_key = ""
        with pytest.raises(AutopilotNotReadyError, match="OpenAI"):
            await service.set_mode("live", AUTHOR, world.now)
        await service.set_mode("off", AUTHOR, world.now)   # apagar siempre se puede


async def test_la_revision_diaria_comprueba_tambien_lo_automatico_antiguo(world):
    for n, (source, days) in enumerate((("auto", 400), ("auto", 5), ("manual", 40))):
        async with world.session() as s:
            deal = await world.deals(s).create_deal({
                "title": f"Producto {n}", "current_price": 10, "affiliate_url": f"https://www.amazon.es/dp/B0VIEJO00{n}",
                "status": "expired", "external_id": f"B0VIEJO00{n}", "source": source, "images": [],
                "published_at": datetime.now(timezone.utc) - timedelta(days=days),
            }, AUTHOR)
            assert deal.status == "expired"
            await s.commit()
    async with world.session() as s:
        checked = {listing.external_id for listing, _ in await CatalogRepository(s).get_checkable()}
    assert checked == {"B0VIEJO000", "B0VIEJO001", "B0VIEJO002"}


async def test_cupo_de_redes_solo_frena_lo_automatico(world):
    now = next_day_at(8, 5)
    async with world.session() as s:
        async def queue(i, automatic):
            return await queue_facebook_post(
                s, world.settings, deal_id=None, telegram_text=f"🍄 X{i}\n\n🛒 https://a.es", card=b"i", image_url=None,
                automatic=automatic, now=now)
        assert [await queue(i, a) for i, a in enumerate((True, True, False, True, False))] == [True, False, True, False, True]


# ── Precio anterior: recomendado, comprobado o inflado ───────────────────────

async def with_history(world, asin, *prices, days=20):
    """Un producto del catálogo que la revisión diaria sigue desde hace `days`."""
    async with world.session() as s:
        product = Product(title="Del catálogo", slug=asin.lower())
        s.add(product)
        await s.flush()
        store = (await s.execute(select(Store))).scalar_one()
        listing = ProductListing(product_id=product.id, store_id=store.id, external_id=asin)
        s.add(listing)
        await s.flush()
        first = world.now.astimezone(MADRID).date() - timedelta(days=days)
        s.add_all(PriceHistory(
            listing_id=listing.id, product_id=product.id, store_id=store.id, observed_on=first + timedelta(days=i),
            price=price, low_price=price, source="price_check", observed_at=world.now,
        ) for i, price in enumerate(prices))
        await s.commit()


async def test_buscador_descarta_los_inflados_con_el_historial_del_catalogo(world):
    await world.mode("live")
    await with_history(world, "B0TEST0001", 70, 71, 72)
    await with_history(world, "B0TEST0002", 70, 71, 72, days=10)
    await world.seed_queue(offer(1), offer(2, brand="LG", title="LG Dos, monitor"))
    assert [c.asin for c in await world.rows(AutopilotCandidate)] == ["B0TEST0002"]
    [product] = await world.rows(AutopilotProduct, asin="B0TEST0001")
    assert product.reasons == ["referencia_inflada"]


async def seen_by_search(world, n, maximum, *, days, average=None):
    """Lo que el buscador apuntó hasta ayer, desde hace 20 días."""
    today = world.now.astimezone(MADRID).date()
    async with world.session() as s:
        s.add(AutopilotProduct(
            asin=f"B0TEST000{n}", parent_asin="", reasons=[], seen_days=days, min_price=60, max_price=maximum,
            sum_price=(average or maximum) * days, first_seen_on=today - timedelta(days=20),
            last_seen_on=today - timedelta(days=1),
        ))
        await s.commit()


@pytest.mark.parametrize("days,price,previous,maximum", [
    (6, 70.0, 100.0, 72), (3, 70.0, 100.0, 72),
    (6, 340.0, 400.0, 330),  # la propia oferta está justo a un 15 % de la referencia
])
async def test_un_inflado_no_vuelve_a_entrar_en_otra_busqueda(world, days, price, previous, maximum):
    await world.mode("live")
    await seen_by_search(world, 1, maximum, days=days)
    inflated = offer(1, price=price, previous=previous)
    for hours in (0, 0, 2, 4, 24):  # misma pasada, mismo día y al día siguiente
        world.now += timedelta(hours=hours)
        await world.seed_queue(inflated, inflated)
        assert await world.count(AutopilotCandidate) == 0
        [product] = await world.rows(AutopilotProduct)
        assert product.reasons == ["referencia_inflada"]
    assert not (await world.tick()).startswith("programado")
    # Cambia el dato que lo causó: la referencia ya es creíble.
    await world.seed_queue(offer(1, price=price * 0.75, previous=maximum))
    assert [c.status for c in await world.rows(AutopilotCandidate)] == ["ready"]


async def test_un_precio_que_no_mejora_el_historial_tampoco_vuelve_a_entrar(world):
    await world.mode("live")
    await seen_by_search(world, 1, 100, days=5, average=66.5)
    for _ in range(3):
        await world.seed_queue(offer(1, price=70.0))
        assert await world.count(AutopilotCandidate) == 0
        [product] = await world.rows(AutopilotProduct)
        assert product.reasons == ["no_mejora_historial"]


@pytest.mark.parametrize("unknown", [False, True])
async def test_una_muestra_rechazada_no_cuenta_como_publicada(world, unknown):
    await world.mode("test")
    await world.seed_queue(offer(1))
    world.bot.ok, world.bot.last_delivery_unknown = False, unknown
    # En la duda se da por enviada, y cuenta.
    assert (await world.tick() == "prueba no enviada") is not unknown
    [candidate] = await world.rows(AutopilotCandidate)
    assert (candidate.tested_at is not None) is unknown
    world.bot.ok, world.bot.last_delivery_unknown = True, False
    await world.mode("live")
    world.now += timedelta(days=1)
    await world.seed_queue(offer(1))
    assert (await world.tick()).startswith("programado") is not unknown


@pytest.mark.parametrize("mode", ["test", "live"])
async def test_un_inflado_que_ya_estaba_en_cola_no_sale(world, mode):
    await world.mode(mode)
    await world.seed_queue(offer(1))
    await with_history(world, "B0TEST0001", 70, 71, 72)
    await world.tick()
    assert world.bot.posts == [] and await world.count(ScheduledDeal) == 0
    [candidate] = await world.rows(AutopilotCandidate)
    assert (candidate.status, candidate.discard_reason) == ("discarded", "referencia_inflada")
    async with world.session() as s:
        counts = await AutopilotRepository(s).filter_counts(world.now.date() - timedelta(days=1))
    assert counts["filters"] == [{"reason": "referencia_inflada", "total": 1, "only_this": 1}]


@pytest.mark.parametrize("basis,prices,expected", [
    ("LIST_PRICE", (), "amazon_list_price"), ("", (), "amazon_list_price"), ("WAS_PRICE", (), "amazon_was_price"),
    ("LIST_PRICE", (100, 90, 80), "own_price_history"),
])
@pytest.mark.parametrize("mode", ["test", "live"])
async def test_el_tipo_de_precio_llega_a_la_tarjeta_y_al_chollo(world, monkeypatch, basis, prices, expected, mode):
    cards = []
    monkeypatch.setattr(deal_photo, "build_deal_card", lambda data, image: cards.append(data) or b"TARJETA")
    await world.mode(mode)
    if prices:
        await with_history(world, "B0TEST0001", *prices)
    await world.seed_queue(offer(1, basis_type=basis))
    await world.tick()
    await world.next_step()
    await world.publish()
    [card] = cards
    assert (card.recommended, card.clear_badge) == (expected == "amazon_list_price", True)
    if mode == "live":
        [deal] = await world.rows(Deal)
        assert (deal.status, deal.price_reference_type) == ("active", expected)


async def test_si_amazon_deja_de_decir_que_lo_cobro_no_sale(world):
    await world.mode("live")
    await world.seed_queue(offer(1, basis_type="WAS_PRICE"))
    await world.tick()
    world.amazon.offers["B0TEST0001"] = offer(1, basis_type="LIST_PRICE")
    await world.next_step()
    await world.publish()
    assert world.bot.posts == []
    [candidate] = await world.rows(AutopilotCandidate)
    assert candidate.discard_reason == "precio_anterior_ha_cambiado"


async def test_lo_que_programa_el_dueno_ni_lleva_tipo_ni_hereda_el_de_una_automatica(world, monkeypatch):
    cards = []
    monkeypatch.setattr(deal_photo, "build_deal_card", lambda data, image: cards.append(data) or b"TARJETA")
    await world.mode("live")
    await world.seed_queue(offer(1))
    await world.tick()
    await world.next_step()
    await world.publish()
    [deal] = await world.rows(Deal)
    assert deal.price_reference_type == "amazon_list_price"
    # El dueño la vuelve a programar con sus precios: es suya a todos los efectos.
    await world.manual("B0TEST0001", world.now + timedelta(minutes=10), deal_id=deal.id)
    world.now += timedelta(minutes=10)
    await world.publish()
    [deal] = await world.rows(Deal)
    assert deal.price_reference_type is None and deal.source == "manual"
    assert (cards[-1].recommended, cards[-1].clear_badge) == (False, False)
    assert "🛒 https://" in world.bot.to(ADMIN)[-1] and "Ver en Amazon" not in world.bot.to(ADMIN)[-1]


async def test_retocada_por_el_dueno_conserva_el_tipo_salvo_que_cambie_el_precio(world):
    await world.mode("live")
    await world.seed_queue(offer(1))
    await world.tick()
    [row] = await world.rows(ScheduledDeal)
    async with world.session() as s:
        await world.schedule(s).update(row.id, {"title": "Mi título", "regular_price": 100})
        await s.commit()
    [deal] = await world.rows(Deal)
    assert deal.price_reference_type == "amazon_list_price"
    async with world.session() as s:
        await world.schedule(s).update(row.id, {"regular_price": 120})
        await s.commit()
    [deal] = await world.rows(Deal)
    assert deal.price_reference_type is None


async def test_las_muestras_pasadas_a_mano_no_se_repiten_en_marcha_ni_sus_variantes(world):
    await world.mode("test")
    await world.seed_queue(offer(1, parent="B0PADRE001"))
    assert (await world.tick()).startswith("prueba enviada")
    await world.mode("live")
    world.now += timedelta(days=2)
    await world.seed_queue(offer(1, parent="B0PADRE001"), offer(2, parent="B0PADRE001", title="Sony Otro color, azul"),
                           offer(3, brand="LG", title="LG Tres Pro, monitor"))
    assert (await world.tick()).startswith("programado B0TEST0003")


async def test_un_pack_en_cola_con_textos_ya_escritos_sale_con_sus_unidades(world):
    await world.mode("test")
    await world.seed_queue(offer(1, title="Sony eero 6 Router, Paquete de 3 | Wifi de malla"))
    async with world.session() as s:
        [c] = (await s.execute(select(AutopilotCandidate))).scalars()
        category = (await s.execute(select(Category).where(Category.parent_id.is_not(None)))).scalars().first()
        c.title = "Sony eero 6 Router"
        c.copy = {"title": c.title, "telegram": "Texto", "short": "Corto", "long": "Largo", "tags": [],
                  "category_id": str(category.parent_id), "subcategory_id": str(category.id)}
        await s.commit()
    await world.tick()
    assert "Sony eero 6 Router, pack de 3" in world.bot.to(ADMIN)[0]
