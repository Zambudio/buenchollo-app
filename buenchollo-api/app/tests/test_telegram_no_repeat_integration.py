"""Canal principal contra PostgreSQL real, cortando el envío en cada momento (ADR-031).

Dos reglas en todas las combinaciones: nunca más de un mensaje sin que el dueño lo pida
expresamente, y nunca cero sin aviso."""

from contextlib import AsyncExitStack, asynccontextmanager
from datetime import timedelta
from itertools import product
from types import SimpleNamespace

import pytest
import pytest_asyncio
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.deal_autopilot.domain.models import AutopilotCandidate
from app.modules.deals.domain.models import Deal
from app.modules.scheduled_deals.application import publication_worker
from app.modules.scheduled_deals.domain.models import ScheduledDeal, ScheduledDealStatus
from app.modules.telegram.api import router
from app.modules.telegram.api.schemas import TelegramNotifyRequest
from app.modules.telegram.application.doubts import DoubtResolver
from app.modules.telegram.application.main_channel import MainChannelPublisher
from app.modules.telegram.domain.exceptions import (
    TelegramAlreadyPublished, TelegramPublicationConflict, TelegramPublicationInProgress, TelegramSendFailed,
    TelegramUnresolvedDoubt,
)
from app.modules.telegram.domain.models import TelegramPublication, TelegramRelay
from app.modules.telegram.infrastructure.doubt_repository import TelegramDoubtRepository
from app.modules.telegram.infrastructure.relay_client import RelayAnswer, RelayHealth
from app.modules.telegram.infrastructure.relay_repository import TelegramRelayRepository
from app.modules.users.domain.models import Profile
from app.tests.test_autopilot_flow_integration import ADMIN, AUTHOR, MAIN, Bot, Crash, next_day_at, offer, pytestmark, world  # noqa: F401

ASIN = "B0TEST0001"
LINK = f"https://www.amazon.es/dp/{ASIN}?tag=nuestro-21"
SEEN, HIDDEN, LOST = "llegó", "llegó y no se ve", "no llegó"


class Messenger:
    """El mensajero, con los estados y reinicios del de verdad (`registro.py`)."""

    def __init__(self):
        self.up, self.cut, self.restart_in_the_middle = True, None, False
        self.ledger, self.channel, self.hidden, self.reachable, self.base = {}, [], False, True, 0

    def health(self):
        return RelayHealth(ready=True, base=str(self.base), owner_id=555) if self.up else None

    def restart(self):
        self.base += 1
        self.ledger = {key: "dudoso" if state == "reservado" else state for key, state in self.ledger.items()}

    def send(self, key, **post):
        (what, arrived), self.cut = self.cut or ("bien", SEEN), None
        if what == "petición perdida":
            return None
        if what == "rechaza":
            self.ledger[key] = "rechazado"
            return self._answer(key)
        self.ledger[key] = "reservado"
        if arrived != LOST:
            self.channel.append(key)
        self.hidden = arrived == HIDDEN
        if what == "bien":
            self.ledger[key] = "enviado"
            return self._answer(key)
        if what == "duda":
            self.ledger[key] = "dudoso"
        self.reachable = False  # la API tampoco puede anular ni preguntar
        if self.restart_in_the_middle:
            self.restart()
        if what == "cae la API":
            raise Crash
        return None

    def cancel(self, key):
        self.ledger.setdefault(key, "anulado")
        return self._answer(key)

    def status(self, key):
        if self.ledger.get(key) == "dudoso" and key in self.channel and not self.hidden:
            self.ledger[key] = "enviado"
        return self._answer(key) if key in self.ledger else None

    def _answer(self, key):
        return RelayAnswer(self.ledger[key], str(self.base), 7) if self.reachable else None


class CutBot(Bot):
    cut = None

    def record_delivery(self, message_id, unknown=False):
        self.last_message_id, self.last_delivery_unknown = message_id or 0, unknown

    def send_photo_bytes(self, content, chat_id=None, caption="", entities=None, deadline=None):
        self.last_delivery_unknown = False
        if chat_id != MAIN or self.cut is None:
            return super().send_photo_bytes(content, chat_id, caption)
        (what, arrived), self.cut = self.cut, None
        if what == "rechaza":
            return False
        if arrived != LOST:
            self.posts.append((chat_id, caption))
        if what == "cae la API":
            raise Crash
        self.last_delivery_unknown = True
        return False


class Scene:
    """El dueño, el publicador automático y los trabajos periódicos sobre la misma base de datos."""

    def __init__(self, flow, monkeypatch):
        self.world, self.service, self.bot = flow, Messenger(), CutBot()
        flow.bot = self.bot
        flow.settings = flow.settings.model_copy(update={"telegram_relay_enabled": True})
        make_worker = flow.worker

        def worker(session):
            made = make_worker(session)
            made.main_channel = self.publisher(session)
            return made

        flow.worker = worker
        monkeypatch.setattr(router, "TelegramBot", lambda token: self.bot)
        monkeypatch.setattr(router, "build_main_channel_publisher", lambda db, settings: self.publisher(db))

    def publisher(self, session):
        async def no_sleep(seconds):
            pass

        ticks = iter(range(0, 1000, 5))
        return MainChannelPublisher(
            self.world.settings, TelegramRelayRepository(self.session), self.service, sleep=no_sleep,
            monotonic=lambda: next(ticks),
        )

    def session(self):
        return AsyncSession(bind=self.world.engine, expire_on_commit=False)

    @property
    def messages(self):
        return len(self.service.channel) + len(self.bot.to(MAIN))

    async def panel(self, *, confirm=False, link=LINK, deal_id=None, channel=MAIN):
        """«publicado», «sin confirmar» o el error que ve el dueño."""
        async with self.world.session() as s:
            try:
                result = await router.notify_deal.__wrapped__(
                    request=None, db=s, settings=self.world.settings, current_user=SimpleNamespace(id=AUTHOR),
                    payload=TelegramNotifyRequest(
                        text=f"🍄 Del panel\n\n🛒 {link}", channel_id=channel, deal_id=deal_id, current_price=70, previous_price=100,
                        image_url="https://m.media-amazon.com/x.jpg", confirm_repeat=confirm,
                    ),
                )
                await s.commit()
            except (TelegramPublicationConflict, TelegramSendFailed, Crash) as exc:
                return type(exc)
        return "sin confirmar" if result["unconfirmed"] else "publicado"

    async def schedule(self):
        self.world.amazon.offers[ASIN] = offer(1)
        self.world.now += timedelta(minutes=5 - self.world.now.minute % 5)
        existing = [{"deal_id": deal.id} for deal in await self.world.rows(Deal)]
        return await self.world.manual(ASIN, self.world.now, telegram_channel_id=MAIN, **(existing or [{}])[0])

    async def work(self):
        try:
            await self.world.publish()
        except Crash:
            pass

    async def check(self):
        async with self.world.session() as s:
            await DoubtResolver(s, self.world.settings, self.service, self.bot).run()

    async def pass_time(self, minutes):
        """En la base de datos, que es el único reloj de los envíos."""
        self.world.now += timedelta(minutes=minutes)
        async with self.world.session() as s:
            changes = ", ".join(f"{c} = {c} - interval '{minutes} minutes'" for c in ("created_at", "closed_at"))
            await s.execute(text(f"UPDATE telegram_relays SET {changes}"))
            await s.commit()

    async def start(self, origin):
        if origin == "panel":
            return await self.panel()
        if origin == "programada":
            await self.schedule()
        else:
            await self.world.mode("live")
            await self.world.seed_queue(offer(1))
            assert (await self.world.tick()).startswith("programado")
            self.world.now += timedelta(minutes=4)
        await self.work()

    async def reset(self):
        async with self.world.session() as s:
            await s.execute(text(
                "TRUNCATE telegram_relays, telegram_publications, scheduled_deals, deals, autopilot_candidates, "
                "autopilot_products, autopilot_state CASCADE"
            ))
            await s.commit()
        self.service.__init__()
        self.bot.__init__()
        self.bot.cut, self.bot.last_delivery_unknown = None, False
        self.world.now = next_day_at(10, 1)

    async def relays(self):
        return {(r.source, r.state) for r in await self.world.rows(TelegramRelay)}


@pytest.fixture
def scene(world, monkeypatch):  # noqa: F811
    return Scene(world, monkeypatch)


CUTS = {
    "mensajero": [("bien", SEEN), ("petición perdida", LOST), ("rechaza", LOST),
                  *product(("duda", "sin respuesta", "cae la API"), (SEEN, HIDDEN, LOST))],
    "bot": [("bien", SEEN), ("rechaza", LOST), *product(("duda", "cae la API"), (SEEN, LOST))],
}


@pytest.mark.parametrize("via", CUTS)
@pytest.mark.parametrize("origin", ["panel", "programada", "automática"])
async def test_ni_dos_mensajes_ni_ninguno_en_silencio(scene, origin, via):
    for cut, restart, insists in product(CUTS[via], (False, True), (False, True)):
        case = f"{cut}, reinicio={restart}, insiste={insists}"
        await scene.reset()
        scene.service.up, scene.service.restart_in_the_middle = via == "mensajero", restart
        (scene.service if via == "mensajero" else scene.bot).cut = None if cut[0] == "bien" else cut
        told = [await scene.start(origin)]
        for minute in range(5, 31, 5):
            if insists and minute <= 10:  # sin confirmar nada
                told.append(await scene.panel())
            await scene.pass_time(5)
            if minute == 5:
                scene.service.reachable = True
                if restart:
                    scene.service.restart()
            await scene.check()
            await scene.work()

        assert scene.messages <= 1, case
        # Ningún envío se queda abierto, y una del dueño solo cuenta como publicada si salió.
        assert {state for _, state in await scene.relays()} <= {"enviado", "fallido", "no_salio", "sin_confirmar"}, case
        for row in await scene.world.rows(ScheduledDeal):
            assert row.status != ScheduledDealStatus.SCHEDULED, case
            if row.origin == "manual" and row.status == ScheduledDealStatus.PUBLISHED:
                assert scene.messages == 1, case
        if scene.messages == 0:
            back_in_queue = [c.status for c in await scene.world.rows(AutopilotCandidate)] == ["ready"]
            assert scene.bot.notices or TelegramSendFailed in told or back_in_queue, case
        if cut[1] == HIDDEN:
            assert scene.bot.notices, case


@asynccontextmanager
async def rejecting(scene, *faults):
    """La BD rechaza, dentro del bloque, los cambios `(operaciones, tabla, condición)`."""
    async with scene.world.session() as s:
        await s.execute(text(
            "CREATE OR REPLACE FUNCTION it_rechaza() RETURNS trigger LANGUAGE plpgsql AS "
            "$$ BEGIN RAISE EXCEPTION 'it_fallo_simulado'; END $$"
        ))
        for operations, table, condition in faults:
            await s.execute(text(
                f"CREATE TRIGGER it_rechaza BEFORE {operations} ON {table} FOR EACH ROW WHEN ({condition}) "
                "EXECUTE FUNCTION it_rechaza()"
            ))
        await s.commit()
    try:
        yield
    finally:
        async with scene.world.session() as s:
            for _, table, _ in faults:
                await s.execute(text(f"DROP TRIGGER it_rechaza ON {table}"))
            await s.commit()


_CLOSING = ("UPDATE OR DELETE", "scheduled_deals", "OLD.claimed_at IS NOT NULL")
_RELAY_MOVES = ("UPDATE", "telegram_relays", "true")
DB_FAULTS = {
    "al reservar": [("UPDATE", "scheduled_deals", "OLD.claimed_at IS NULL AND NEW.claimed_at IS NOT NULL")],
    "al guardar el resultado": [("UPDATE", "scheduled_deals", "NEW.status = 'publicado' AND NEW.cancellation_reason IS NULL")],
    "al guardar y al cerrar": [_CLOSING],
    "al abrir el encargo": [("INSERT", "telegram_relays", "true")],
    "al cerrar el encargo": [_RELAY_MOVES],
    "en las dos tablas": [_CLOSING, _RELAY_MOVES],
}


@pytest.mark.parametrize("fault", DB_FAULTS)
@pytest.mark.parametrize("via", CUTS)
@pytest.mark.parametrize("origin", ["programada", "automática"])
async def test_un_fallo_de_la_bd_ni_repite_ni_da_por_enviado(scene, origin, via, fault):
    """Cada forma de acabar un envío, con cada escritura que puede fallar a la vez."""
    for cut, (restart, down_for) in product(CUTS[via], ((False, 1), (True, 3))):
        case = f"{cut}, reinicio={restart}, pasos sin BD={down_for}"
        await scene.reset()
        publication_worker._outcomes.clear()
        scene.service.up = via == "mensajero"
        (scene.service if via == "mensajero" else scene.bot).cut = None if cut[0] == "bien" else cut
        async with AsyncExitStack() as down:
            await down.enter_async_context(rejecting(scene, *DB_FAULTS[fault]))
            await scene.start(origin)
            if restart:  # del scheduler: se olvida cómo acabó
                publication_worker._outcomes.clear()
            for _ in range(down_for - 1):
                scene.world.now += timedelta(minutes=5)  # solo el reloj: la BD no deja tocar los envíos
                await scene.work()
        scene.service.reachable = True
        for _ in range(6):
            await scene.pass_time(5)
            await scene.check()
            await scene.work()

        assert scene.messages <= 1, case
        assert {state for _, state in await scene.relays()} <= {"enviado", "fallido", "no_salio", "sin_confirmar"}, case
        for row in await scene.world.rows(ScheduledDeal):
            assert row.status != ScheduledDealStatus.SCHEDULED, case
            if row.origin == "manual" and row.status == ScheduledDealStatus.PUBLISHED:
                assert scene.messages == 1, case
        if scene.messages == 0:
            back_in_queue = [c.status for c in await scene.world.rows(AutopilotCandidate)] == ["ready"]
            assert scene.bot.notices or back_in_queue, case
        if cut[1] == HIDDEN and scene.messages:
            assert scene.bot.notices, case


_CHECKING = ("UPDATE", "scheduled_deals", f"NEW.cancellation_reason = '{publication_worker.CHECKING}'")


@pytest.mark.parametrize("fault", [_CLOSING, _CHECKING], ids=["ni cerrarla", "solo el resultado"])
@pytest.mark.parametrize("via", CUTS)
async def test_una_en_duda_que_no_se_guarda_sigue_en_duda(scene, via, fault):
    """Ni publicada ni en error hasta que se sepa, y entonces lo que haya pasado."""
    async with rejecting(scene, fault):
        await doubt(scene, "programada", via, SEEN)
    [row] = await scene.world.rows(ScheduledDeal)
    # Lo que envía el bot no se puede buscar: si la BD deja, se cierra ya como «no consta».
    closed = via == "bot" and fault is _CHECKING
    assert row.status == (ScheduledDealStatus.ERROR if closed else ScheduledDealStatus.SCHEDULED)
    assert row.claimed_at is not None and row.id not in publication_worker._outcomes
    for _ in range(3):
        await scene.pass_time(5)
        await scene.check()
        await scene.work()
    [row] = await scene.world.rows(ScheduledDeal)
    # El bot no puede leer el canal: lo suyo no llega a saberse y lo mira el dueño.
    known = via == "mensajero"
    assert row.status == (ScheduledDealStatus.PUBLISHED if known else ScheduledDealStatus.ERROR)
    [(_, notice)] = scene.bot.notices
    # Si salió, tampoco se guardó en las colas de las demás redes.
    assert scene.messages == 1 and (publication_worker.SAVE_FAILED in notice) == known


@pytest.mark.parametrize("conflict, status", [
    (TelegramAlreadyPublished, ScheduledDealStatus.PUBLISHED),
    (TelegramUnresolvedDoubt, ScheduledDealStatus.ERROR),
    (TelegramPublicationInProgress, ScheduledDealStatus.PUBLISHED),  # libre el turno, sale ella
])
async def test_un_choque_que_no_se_guarda_se_cierra_como_choque(scene, monkeypatch, conflict, status):
    await scene.schedule()
    publish = MainChannelPublisher.publish

    async def clash(*args, **kwargs):
        raise conflict()

    monkeypatch.setattr(MainChannelPublisher, "publish", clash)
    async with rejecting(scene, _CLOSING):
        await scene.work()
        [row] = await scene.world.rows(ScheduledDeal)
        assert row.status == ScheduledDealStatus.SCHEDULED and row.claimed_at is not None
    monkeypatch.setattr(MainChannelPublisher, "publish", publish)
    for _ in range(4):
        await scene.pass_time(5)
        await scene.work()
    [row] = await scene.world.rows(ScheduledDeal)
    assert row.status == status
    assert scene.messages == (conflict is TelegramPublicationInProgress)


def without_messenger(scene):
    """El envío directo, sin el registro que también frena los repetidos."""
    make_worker = scene.world.worker

    def worker(session):
        made = make_worker(session)
        made.main_channel = None
        return made

    scene.world.worker = worker


async def test_una_automatica_que_sale_y_luego_falla_no_vuelve_a_la_cola(scene, monkeypatch):
    """El error salta después de enviar: no consta que no saliera."""
    without_messenger(scene)
    send = scene.bot.send_photo_bytes

    def breaks(*args, **kwargs):
        send(*args, **kwargs)
        raise RuntimeError("se rompe después de enviar")

    with monkeypatch.context() as patch:
        patch.setattr(scene.bot, "send_photo_bytes", breaks)
        await scene.start("automática")
    for _ in range(3):
        await scene.pass_time(5)
        await scene.work()
    [row] = await scene.world.rows(ScheduledDeal)
    [candidate] = await scene.world.rows(AutopilotCandidate)
    assert row.status == ScheduledDealStatus.PUBLISHED and candidate.status != "ready"
    assert scene.messages == 1


async def test_lo_apuntado_de_otra_reserva_no_cuenta_para_la_actual(scene, monkeypatch):
    """Un choque de antes no puede soltar, y reenviar, una que ahora está en duda."""
    without_messenger(scene)
    scene.bot.cut = ("duda", SEEN)
    await scene.schedule()
    await scene.work()
    [row] = await scene.world.rows(ScheduledDeal)
    assert row.claimed_at is not None
    before = (row.claimed_at - timedelta(minutes=5), TelegramPublicationInProgress())
    monkeypatch.setitem(publication_worker._outcomes, row.id, before)
    for _ in range(5):
        await scene.pass_time(5)
        await scene.work()
    [row] = await scene.world.rows(ScheduledDeal)
    assert row.status == ScheduledDealStatus.ERROR and scene.messages == 1


async def doubt(scene, origin, via, arrived=LOST):
    """Un envío que queda en duda y el dueño no puede ver todavía cómo acabó."""
    scene.service.up = via == "mensajero"
    (scene.service if via == "mensajero" else scene.bot).cut = ("duda", arrived)
    await scene.start(origin)
    scene.service.up = scene.service.reachable = True


@pytest.mark.parametrize("via", CUTS)
async def test_e1_una_automatica_en_duda_se_marca_y_se_avisa(scene, via):
    await doubt(scene, "automática", via)
    for _ in range(3):
        await scene.pass_time(5)
        await scene.check()
    [(_, notice)] = scene.bot.notices
    assert offer(1).raw_title in notice and "No se ha podido saber" in notice
    assert await scene.relays() == {("auto", "sin_confirmar")}


@pytest.mark.parametrize("second", ["mensajero", "bot"])
@pytest.mark.parametrize("arrived", [SEEN, LOST])
async def test_e2_mientras_se_comprueba_ni_confirmando_sale_por_ninguna_via(scene, second, arrived):
    await doubt(scene, "automática", "mensajero", arrived)
    scene.service.up = second == "mensajero"
    for _ in range(2):
        assert await scene.panel(confirm=True) is TelegramPublicationInProgress
        await scene.pass_time(4)
    assert await scene.panel(link="https://www.amazon.es/dp/B0TEST0002") == "publicado"  # otro producto
    await scene.check()
    await scene.pass_time(4)
    # Acabado el plazo hay que pedirlo expresamente.
    before = scene.messages
    assert issubclass(await scene.panel(), TelegramAlreadyPublished) and scene.messages == before
    assert await scene.panel(confirm=True) == "publicado"


@pytest.mark.parametrize("via", CUTS)
@pytest.mark.parametrize("origin", ["panel", "automática"])
@pytest.mark.parametrize("reviewed", [True, False])
@pytest.mark.parametrize("hours", [2, 23])
async def test_e3_una_programada_despues_de_una_duda_nunca_se_da_por_hecha(scene, origin, via, reviewed, hours):
    await doubt(scene, origin, via)
    for _ in range(3):
        await scene.pass_time(5)
        await scene.check()
    assert len(scene.bot.notices) == 1
    if reviewed:
        async with scene.world.session() as s:
            repo = TelegramDoubtRepository(s)
            for pending in await repo.to_review():
                await repo.mark_reviewed(pending.key, scene.world.now)
            await s.commit()
    await scene.pass_time(hours * 60)
    scene.world.now = next_day_at(18)
    scheduled_id = await scene.schedule()
    await scene.work()
    await scene.check()
    [row] = await scene.world.rows(ScheduledDeal, id=scheduled_id)
    if reviewed:
        assert (scene.messages, row.status, len(scene.bot.notices)) == (1, ScheduledDealStatus.PUBLISHED, 1)
    else:
        assert (scene.messages, row.status) == (0, ScheduledDealStatus.ERROR)
        assert row.title in scene.bot.notices[-1][1] and "No han salido" in scene.bot.notices[-1][1]


@pytest.mark.parametrize("origin", ["panel", "automática"])
@pytest.mark.parametrize("restart", [True, False])
async def test_e4_el_plazo_de_repetidos_cuenta_desde_que_se_supo(scene, origin, restart):
    await doubt(scene, origin, "mensajero", HIDDEN)
    scheduled_id = await scene.schedule()
    await scene.work()
    await scene.pass_time(9)
    if restart:
        scene.service.restart()
    scene.service.hidden = False
    await scene.check()
    await scene.pass_time(2)
    assert await scene.panel() is TelegramAlreadyPublished
    await scene.work()
    [row] = await scene.world.rows(ScheduledDeal, id=scheduled_id)
    assert (row.status, row.cancellation_reason) == (
        ScheduledDealStatus.PUBLISHED, publication_worker.ALREADY_PUBLISHED)
    assert scene.messages == 1 and scene.bot.notices == []


async def test_una_programada_en_duda_se_publica_o_se_marca_cuando_se_sabe(scene):
    for arrived, status in ((SEEN, ScheduledDealStatus.PUBLISHED), (LOST, ScheduledDealStatus.ERROR)):
        await scene.reset()
        await doubt(scene, "programada", "mensajero", arrived)
        [row] = await scene.world.rows(ScheduledDeal)
        assert (row.status, row.cancellation_reason) == (ScheduledDealStatus.SCHEDULED, publication_worker.CHECKING)
        [deal] = await scene.world.rows(Deal)
        assert deal.status == "active"  # la web no depende de Telegram
        for _ in range(3):
            await scene.pass_time(5)
            await scene.check()
            await scene.work()
        [row] = await scene.world.rows(ScheduledDeal)
        assert row.status == status and len(scene.bot.notices) == (arrived == LOST)
        # Las demás redes ya la tenían: no puede decir que falte en ellas.
        assert row.cancellation_reason == (None if arrived == SEEN else publication_worker.UNCONFIRMED)


@pytest.mark.parametrize("origin", ["programada", "automática"])
async def test_si_el_proceso_cae_con_el_envio_hecho_se_dice_que_falta_en_las_redes(scene, monkeypatch, origin):
    async def crash(self, *args):
        raise Crash

    publication_worker._outcomes.clear()  # lo que dejara otra prueba
    with monkeypatch.context() as falling:
        falling.setattr(publication_worker.ScheduledPublicationWorker, "_record", crash)
        await scene.start(origin)
    assert scene.messages == 1 and not publication_worker._outcomes
    for _ in range(3):
        await scene.pass_time(5)
        await scene.check()
        await scene.work()

    [row] = await scene.world.rows(ScheduledDeal)
    assert (row.status, row.cancellation_reason) == (ScheduledDealStatus.PUBLISHED, publication_worker.SAVE_FAILED)
    assert scene.messages == 1
    # Una automática no avisa: el motivo queda en el panel.
    assert [row.title in n and "otras redes" in n for _, n in scene.bot.notices] == [True] * (origin == "programada")


async def test_una_automatica_que_choca_se_salta_y_sigue_otra(scene):
    await scene.world.mode("live")
    await scene.world.seed_queue(offer(1), offer(2))
    first = await scene.world.tick()
    asin = first.split()[1]
    assert await scene.panel(link=f"https://www.amazon.es/dp/{asin}") == "publicado"
    scene.world.now += timedelta(minutes=4)
    await scene.work()
    assert scene.messages == 1 and await scene.world.count(ScheduledDeal) == 0
    state = {c.asin: c.status for c in await scene.world.rows(AutopilotCandidate)}
    assert state.pop(asin) == "discarded" and list(state.values()) == ["ready"]
    assert scene.bot.notices == []


# ── Instagram y Facebook: qué cuenta como repetirlo a propósito ──────────────

async def _publish_and_age(scene, minutes, **changes):
    """El chollo sale en el canal principal desde el panel y pasa el tiempo."""
    assert await scene.panel(deal_id=changes.pop("deal_id")) == "publicado"
    async with scene.world.session() as s:
        [post] = (await s.execute(select(TelegramPublication))).scalars()
        post.sent_at -= timedelta(minutes=minutes)
        for name, value in changes.items():
            setattr(post, name, value)
        await s.commit()
    await scene.pass_time(minutes)


@pytest_asyncio.fixture
async def deal_id(scene):
    async with scene.world.session() as s:
        deal = Deal(title="Producto", slug="producto", current_price=70, previous_price=100, status="active",
                    affiliate_url=LINK, external_id=ASIN, images=[])
        s.add_all([deal, Profile(user_id=AUTHOR)])
        await s.commit()
        return deal.id


async def test_el_boton_publicar_otra_vez_es_repetirlo(scene, deal_id):
    await _publish_and_age(scene, 1, deal_id=deal_id)
    assert await scene.panel(deal_id=deal_id) is TelegramAlreadyPublished
    assert await scene.panel(deal_id=deal_id, confirm=True) == "publicado"
    assert [event.repeat for event in scene.world.published] == [False, True]


@pytest.mark.parametrize(("minutes", "changes", "repeat"), [
    (11, {}, True),
    (11, {"channel_id": ADMIN}, False),  # del Admin al principal
    (11, {"telegram_message_id": None}, False),  # el envío anterior quedó en duda
    (9, {"channel_id": ADMIN}, False),
])
async def test_publicarlo_a_mano_un_rato_despues_en_el_mismo_canal_es_repetirlo(scene, deal_id, minutes, changes, repeat):
    await _publish_and_age(scene, minutes, deal_id=deal_id, **changes)
    async with scene.world.session() as s:
        await s.execute(text("TRUNCATE telegram_relays"))
        await s.commit()
    assert await scene.panel(deal_id=deal_id) == "publicado"
    assert [event.repeat for event in scene.world.published] == [False, repeat]


async def test_un_reintento_justo_despues_no_es_repetirlo(scene, deal_id):
    """Sin mensajero que lo frene (canal Admin): puede ser un corte o un doble clic."""
    for _ in range(2):
        assert await scene.panel(deal_id=deal_id, channel=ADMIN) == "publicado"
    assert [event.repeat for event in scene.world.published] == [False, False]


async def test_una_programada_nunca_es_repetirlo(scene):
    await scene.schedule()
    await scene.work()
    assert [event.repeat for event in scene.world.published] == [False]
