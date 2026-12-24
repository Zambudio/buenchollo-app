"""Canal principal: publica el mensajero o el bot, nunca los dos (ADR-031)."""

import io
from types import SimpleNamespace

import pytest
import requests
from PIL import Image

from app.core.config import Settings
from app.modules.scheduled_deals.domain.models import ScheduledDealStatus
from app.modules.telegram.application import main_channel
from app.modules.telegram.application.main_channel import MainChannelPublisher, content_of
from app.modules.telegram.application.relay_watch import check_relay_session, run_relay_watch
from app.modules.telegram.domain.exceptions import TelegramAlreadyPublished
from app.modules.telegram.infrastructure.relay_client import RelayAnswer, RelayClient, RelayHealth
from app.modules.telegram.infrastructure.telegram_bot import TelegramBot

MAIN, ADMIN = "-1001", "-1002"
SETTINGS = Settings(
    telegram_enabled=True, telegram_relay_enabled=True, telegram_bot_token="tok", telegram_main_channel_id=MAIN,
    telegram_admin_channel_id=ADMIN, telegram_ops_chat_id="",
)
CARD = b"\xff\xd8\xfftarjeta"


class Channel:
    """Lo que hay publicado, venga de quien venga."""

    def __init__(self):
        self.posts = []


class FakeBot(TelegramBot):
    def __init__(self, channel, fail=None):
        super().__init__("tok")
        self.channel, self.fail = channel, fail
        self.image = CARD

    def _post(self, method, what, **request):
        self._reset_result()
        if self.fail == "rechazo":
            self.last_error = "Telegram error 400"
            return False
        self.channel.posts.append("bot")
        if self.fail == "duda":
            self.last_delivery_unknown = True
            return False
        self.last_message_id = 50
        return True

    def download_image(self, url, deadline=None):
        return self.image


class FakeRelays:
    """`telegram_relays` en memoria, con los pasos ya confirmados."""

    def __init__(self):
        self.rows, self.steps, self.fail_on = {}, [], None

    async def open(self, key, *, channel_id, content, title, source, state, confirmed=False, doubts_since=None):
        if key in self.rows:
            raise TelegramAlreadyPublished()
        self.rows[key] = state
        return key

    async def move(self, key, before, after, *, message_id=None, reason=None):
        if self.fail_on == after:
            raise ConnectionError("BD caída")
        if self.rows[key] not in before:
            return False
        self.rows[key] = after
        self.steps.append((after, message_id))
        return True


class FakeService:
    """El mensajero, con los mismos estados que el de verdad."""

    def __init__(self, channel, *, outcome="enviado", ready=True, answers=True, cancel_answers=True):
        self.channel, self.outcome, self.ready = channel, outcome, ready
        self.answers, self.cancel_answers = answers, cancel_answers
        self.state, self.base, self.base_on_cancel = None, "arranque-1", None
        self.received, self.lost_on_the_way = None, False

    def health(self):
        return self.ready and RelayHealth(ready=self.ready is True, base=self.base, reason="en pausa") or None

    def send(self, key, **post):
        self.received = post
        if self.lost_on_the_way:
            return None
        if self.outcome in ("enviado", "dudoso"):
            self.channel.posts.append("mensajero")
        self.state = self.outcome
        return self._answer() if self.answers else None

    def cancel(self, key):
        if not self.cancel_answers:
            return None
        self.state = self.state or "anulado"
        self.base = self.base_on_cancel or self.base
        return self._answer()

    def _answer(self):
        return RelayAnswer(self.state, self.base, 77 if self.state == "enviado" else None)


@pytest.fixture
def channel():
    return Channel()


@pytest.fixture
def relays():
    return FakeRelays()


def publisher(service, relays, settings=SETTINGS):
    ticks = iter(range(1000))

    async def no_sleep(seconds):
        pass

    return MainChannelPublisher(settings, relays, service, sleep=no_sleep, monotonic=lambda: next(ticks))


async def publish(service, relays, bot, **changes):
    post = {
        "text": "🍄 Chollo", "entities_for": lambda text: [{"type": "bold", "offset": 0, "length": len(text)}],
        "image_url": "https://img/x", "chat_id": MAIN, "card": CARD, "data": None, **changes,
    }
    return await publisher(service, relays).publish(
        bot, key="p-1", content="deal-1", title="Chollo", source="panel", **post)


def test_solo_actua_en_el_canal_principal_y_encendido(channel, relays):
    service = FakeService(channel)
    assert publisher(service, relays).handles(MAIN)
    assert not publisher(service, relays).handles(ADMIN)
    assert not publisher(service, relays).handles("-1009")
    off = SETTINGS.model_copy(update={"telegram_relay_enabled": False})
    assert not publisher(service, relays, off).handles(MAIN)


def test_apagado_por_defecto_y_sin_telegram():
    assert Settings.model_fields["telegram_relay_enabled"].default is False
    assert Settings(telegram_enabled=False, telegram_relay_enabled=True).telegram_relay_enabled is False


@pytest.mark.asyncio
async def test_lo_publica_el_mensajero_y_el_bot_lo_registra_como_suyo(channel, relays):
    bot, service = FakeBot(channel), FakeService(channel)
    assert await publish(service, relays, bot) == "🍄 Chollo"
    assert channel.posts == ["mensajero"]
    assert (bot.last_message_id, bot.last_delivery_unknown) == (77, False)
    assert relays.steps == [("enviado", 77)]
    assert service.received["photo"] == CARD and service.received["channel"] == MAIN
    assert service.received["entities"][0]["length"] == len("🍄 Chollo")


@pytest.mark.asyncio
@pytest.mark.parametrize("service", [
    {"ready": False}, {"ready": "a medias"}, {"outcome": "rechazado"}, {"outcome": "rechazado", "answers": False},
])
async def test_si_es_seguro_que_no_ha_salido_publica_el_bot(channel, relays, service):
    bot = FakeBot(channel)
    assert await publish(FakeService(channel, **service), relays, bot)
    assert channel.posts == ["bot"] and bot.last_message_id == 50
    assert relays.rows == {"p-1": "enviado"}


@pytest.mark.asyncio
async def test_peticion_perdida_se_anula_y_sale_por_el_bot(channel, relays):
    service = FakeService(channel)
    service.lost_on_the_way = True
    assert await publish(service, relays, FakeBot(channel))
    assert service.state == "anulado" and channel.posts == ["bot"]


@pytest.mark.asyncio
async def test_enviado_pero_sin_respuesta_no_se_repite(channel, relays):
    bot = FakeBot(channel)
    assert await publish(FakeService(channel, answers=False), relays, bot)
    assert channel.posts == ["mensajero"] and bot.last_message_id == 77


@pytest.mark.asyncio
@pytest.mark.parametrize("service, base", [
    ({"outcome": "dudoso"}, None),
    ({"answers": False, "cancel_answers": False}, None),
    # Base de datos perdida o copia restaurada: no recuerda la clave y contesta «anulado».
    ({"outcome": "enviado", "answers": False}, "arranque-2"),
    ({"outcome": "reservado", "answers": False}, None),
])
async def test_una_duda_no_se_repite_y_se_dice(channel, relays, service, base):
    bot, fake = FakeBot(channel), FakeService(channel, **service)
    if base:
        fake.base_on_cancel = base
        fake.send = lambda key, **post: channel.posts.append("mensajero")
    assert await publish(fake, relays, bot) == "🍄 Chollo"
    assert channel.posts.count("bot") == 0
    assert bot.last_delivery_unknown is True and bot.last_message_id is None
    assert relays.rows == {"p-1": "dudoso"}


@pytest.mark.asyncio
async def test_si_no_se_puede_apuntar_el_paso_al_bot_no_publica_nadie(channel, relays):
    relays.fail_on = "bot_enviando"
    with pytest.raises(ConnectionError):
        await publish(FakeService(channel, outcome="rechazado"), relays, FakeBot(channel))
    assert channel.posts == []


@pytest.mark.asyncio
async def test_si_otro_proceso_ya_cerro_el_encargo_no_publica_el_bot(channel, relays):
    service = FakeService(channel, outcome="rechazado")
    send = service.send

    def closed_meanwhile(key, **post):
        relays.rows[key] = "dudoso"
        return send(key, **post)

    service.send = closed_meanwhile
    with pytest.raises(RuntimeError):
        await publish(service, relays, FakeBot(channel))
    assert channel.posts == []


@pytest.mark.asyncio
async def test_publicado_aunque_falle_el_cierre_en_la_bd(channel, relays):
    relays.fail_on = "enviado"
    assert await publish(FakeService(channel), relays, FakeBot(channel)) == "🍄 Chollo"
    assert channel.posts == ["mensajero"]


@pytest.mark.asyncio
@pytest.mark.parametrize("fail, state, sent", [("rechazo", "fallido", False), ("duda", "sin_confirmar", True)])
async def test_resultado_del_bot(channel, relays, fail, state, sent):
    result = await publish(FakeService(channel, ready=False), relays, FakeBot(channel, fail), image_url=None, card=None)
    assert (result is not None) == sent
    assert relays.rows == {"p-1": state}


@pytest.mark.asyncio
async def test_sin_tarjeta_pasa_la_foto_original_en_jpeg(channel, relays):
    bot, service = FakeBot(channel), FakeService(channel)
    webp = io.BytesIO()
    Image.new("RGBA", (20, 20), (0, 0, 0, 0)).save(webp, "WEBP")
    bot.image = webp.getvalue()
    await publish(service, relays, bot, card=None)
    assert service.received["photo"].startswith(b"\xff\xd8\xff")


@pytest.mark.asyncio
@pytest.mark.parametrize("image", [None, b"no es una foto"])
async def test_sin_foto_utilizable_no_llama_al_mensajero(channel, relays, image):
    bot, service = FakeBot(channel), FakeService(channel)
    bot.image = image
    await publish(service, relays, bot, card=None)
    assert service.received is None and channel.posts == ["bot"]


@pytest.mark.asyncio
async def test_solo_texto(channel, relays):
    service = FakeService(channel)
    await publish(service, relays, FakeBot(channel), card=None, image_url=None)
    assert service.received["photo"] is None and channel.posts == ["mensajero"]


def test_el_enlace_corto_cuenta_como_su_producto():
    """Lo del dueño lleva `link.amazon`, que no dice el producto."""
    short, long = "🛒 https://link.amazon/B0ABC", "🛒 https://www.amazon.es/dp/B0D9WH9WLD?tag=a-21"
    assert content_of("ficha", short, "B0D9WH9WLD") == content_of(None, long)
    assert content_of("ficha", short, "awin-123") == content_of("ficha", short) == "ficha"


def test_contenido_por_chollo_o_por_texto():
    assert content_of("deal-1", "a") == "deal-1"
    assert content_of(None, "a ") == content_of(None, "a") != content_of(None, "b")
    assert len(content_of(None, "a")) <= 80
    # El mismo producto, con ficha o todavía sin ella y con otro texto.
    link = "https://www.amazon.es/dp/B0TEST0001"
    assert content_of(None, f"Uno\n\n🛒 {link}?tag=a-21\n\nfin") == content_of("deal-1", f"Dos {link}/ref=x") == link


# ── Cliente HTTP ─────────────────────────────────────────────────────────────

class Http:
    def __init__(self, status=200, data=None, error=None):
        self.status, self.data, self.error, self.calls = status, data, error, []

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        if self.error:
            raise self.error

        def parse():
            if self.data is None:
                raise ValueError
            return self.data

        return SimpleNamespace(status_code=self.status, json=parse)


def test_el_cliente_lleva_el_token_en_la_cabecera():
    http = Http(data={"estado": "enviado", "message_id": 7, "base": "b", "motivo": None})
    answer = RelayClient("http://m:8080/", "secreto", http=http).send(
        "p-1", channel=MAIN, text="t", entities=[], photo=b"x", expires=1.0)
    assert answer == RelayAnswer("enviado", "b", 7)
    method, url, kwargs = http.calls[0]
    assert (method, url) == ("POST", "http://m:8080/relays") and "secreto" not in url
    assert kwargs["headers"] == {"Authorization": "Bearer secreto"} and kwargs["json"]["foto"] == "eA=="


@pytest.mark.parametrize("http", [
    Http(error=requests.ConnectionError()), Http(error=requests.ReadTimeout()), Http(500, {"estado": "enviado", "base": "b"}),
    Http(data=None), Http(data=[]), Http(data={"estado": "enviado"}),
])
def test_lo_que_no_se_entiende_es_no_se_sabe(http):
    client = RelayClient("http://m", "t", http=http)
    assert client.cancel("p-1") is None and client.health() is None


# ── Aviso de sesión cerrada ──────────────────────────────────────────────────

class WatchClient:
    def __init__(self, health):
        self._health, self.notified = health, 0

    def health(self):
        return self._health

    def session_notified(self):
        self.notified += 1


class NoticeBot:
    def __init__(self, ok=True):
        self.ok, self.sent = ok, []

    def send_admin_notification(self, text, chat_id=None):
        self.sent.append(chat_id)
        return self.ok


LOST = RelayHealth(ready=False, base="b", session_lost=True, owner_id=555)


def test_avisa_en_privado_una_vez():
    client, bot = WatchClient(LOST), NoticeBot()
    assert check_relay_session(SETTINGS, client, bot)
    assert bot.sent == ["555"] and client.notified == 1
    ops = SETTINGS.model_copy(update={"telegram_ops_chat_id": "777"})
    check_relay_session(ops, client, bot)
    assert bot.sent[-1] == "777"


def test_nunca_avisa_a_un_canal():
    client, bot = WatchClient(RelayHealth(ready=False, base="b", session_lost=True)), NoticeBot()
    ops = SETTINGS.model_copy(update={"telegram_ops_chat_id": ADMIN})
    assert not check_relay_session(ops, client, bot)
    assert bot.sent == [] and client.notified == 0


def test_si_el_aviso_no_llega_se_reintenta():
    client = WatchClient(LOST)
    assert not check_relay_session(SETTINGS, client, NoticeBot(ok=False))
    assert client.notified == 0


@pytest.mark.parametrize("health", [None, RelayHealth(ready=False, base="b", reason="en pausa")])
def test_otros_problemas_no_avisan(health):
    bot = NoticeBot()
    check_relay_session(SETTINGS, WatchClient(health), bot)
    assert bot.sent == []


def test_apagado_no_pregunta(monkeypatch):
    monkeypatch.setattr("app.modules.telegram.application.relay_watch.RelayClient", None)
    run_relay_watch(SETTINGS.model_copy(update={"telegram_relay_enabled": False}))


# ── Programaciones ───────────────────────────────────────────────────────────

@pytest.mark.asyncio
@pytest.mark.parametrize("channel_id, who", [(MAIN, "mensajero"), (None, "mensajero"), (ADMIN, "bot")])
async def test_las_programaciones_usan_el_mensajero_solo_en_el_principal(channel, relays, channel_id, who):
    from app.tests.test_scheduled_publication_worker import scheduled_deal, worker_for

    scheduled = scheduled_deal()
    scheduled.asin, scheduled.web_ready, scheduled.telegram_channel_id = None, False, channel_id
    scheduled.affiliate_url = "https://www.coolmod.com/producto"
    recorded = {}

    class Publications:
        async def record(self, **kwargs):
            recorded.update(kwargs)

    worker, bot = worker_for(scheduled, None, FakeBot(channel))
    worker.main_channel_id, worker.publications = MAIN, Publications()
    worker.whatsapp_auto = lambda channel_id: True
    worker.main_channel = publisher(FakeService(channel), relays)
    await worker.process_due(now=scheduled.scheduled_at)

    assert channel.posts == [who]
    assert scheduled.status == ScheduledDealStatus.PUBLISHED
    assert recorded["message_id"] == (77 if who == "mensajero" else 50)
    assert all(key.startswith("s-schedule-id-") for key in relays.rows)


# ── Panel ────────────────────────────────────────────────────────────────────

def test_el_panel_no_publica_dos_veces_con_la_misma_clave(channel, relays, monkeypatch):
    from unittest.mock import AsyncMock, MagicMock

    from fastapi.testclient import TestClient

    from app.core.config import get_settings
    from app.core.database import get_db
    from app.core.rate_limit import limiter
    from app.core.security import require_admin
    from app.main import app

    async def _db():
        yield MagicMock(execute=AsyncMock(), flush=AsyncMock(), rollback=AsyncMock())

    limiter.reset()
    recorded = []

    async def _record(*args, **kwargs):
        recorded.append(kwargs["message_id"])

    router = "app.modules.telegram.api.router"
    monkeypatch.setattr(f"{router}.TelegramBot", lambda token: FakeBot(channel))
    monkeypatch.setattr(f"{router}.record_safely", _record)
    monkeypatch.setattr(f"{router}.whatsapp_publishes", lambda *a: True)
    monkeypatch.setattr(f"{router}.events.publish", AsyncMock())
    monkeypatch.setattr(f"{router}.audit_log", AsyncMock())
    monkeypatch.setattr(
        f"{router}.build_main_channel_publisher", lambda db, settings: publisher(FakeService(channel), relays, settings)
    )
    app.dependency_overrides[require_admin] = lambda: SimpleNamespace(id="admin-1")
    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_settings] = lambda: SETTINGS
    body = {"text": "🍄 Chollo", "channel_id": MAIN, "publication_key": "11111111-1111-4111-8111-111111111111"}
    try:
        client = TestClient(app)
        first, second = client.post("/v1/telegram/notify", json=body), client.post("/v1/telegram/notify", json=body)
        admin = client.post("/v1/telegram/notify", json={**body, "channel_id": ADMIN})
    finally:
        app.dependency_overrides.clear()
        limiter.reset()
    assert first.status_code == 200 and first.json()["ok"]
    assert second.status_code == 409 and second.json()["code"] == "ALREADY_PUBLISHED"
    assert admin.status_code == 200
    assert channel.posts == ["mensajero", "bot"] and recorded == [77, 50]


def test_los_plazos_caben_en_la_peticion_del_panel():
    from app.modules.telegram.infrastructure import relay_client

    # Cloudflare corta a los 100 s; el resto es para el bot de respaldo.
    worst = sum(relay_client.HEALTH_TIMEOUT) + sum(relay_client.SEND_TIMEOUT) + main_channel.CANCEL_SECONDS
    assert worst + sum(relay_client.CANCEL_TIMEOUT) < 90
