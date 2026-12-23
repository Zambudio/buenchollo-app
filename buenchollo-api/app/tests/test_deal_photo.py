"""Foto de cada publicación de chollo: tarjeta de oferta o foto original."""

from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.core.config import get_settings
from app.modules.telegram.application import deal_photo
from app.modules.telegram.application.deal_card import DealCardData
from app.modules.telegram.application.deal_photo import (
    card_data,
    deal_card_data,
    render_card,
    send_deal_post,
    store_name_of,
)
from app.modules.telegram.application.whatsapp_copy import send_whatsapp_copy


class FakeBot:
    def __init__(self, *, image=b"foto", photo_ok=True, unknown=False):
        self.image = image
        self.photo_ok = photo_ok
        self.unknown = unknown
        self.calls = []
        self.last_delivery_unknown = False
        self.last_error = None

    def download_image(self, url, deadline=None):
        self.calls.append(("download", url))
        return self.image

    def send_photo_bytes(self, content, chat_id=None, caption="", entities=None, deadline=None):
        self.calls.append(("bytes", content, caption))
        self.last_delivery_unknown = self.unknown
        return self.photo_ok

    def send_preformatted(self, text, entities, image_url=None, chat_id=None):
        self.calls.append(("url", image_url, text))
        return True


@pytest.fixture(autouse=True)
def _card_on(monkeypatch):
    monkeypatch.setattr(deal_photo, "build_deal_card", lambda data, image: b"TARJETA")
    yield


def _data():
    return DealCardData(99, 159, "Amazon")


def _no_entities(text):
    return []


# ── Datos ────────────────────────────────────────────────────────────────────

def test_card_data_converts_decimals_and_strips_store():
    assert card_data(Decimal("99.90"), Decimal("159"), " Coolmod ") == DealCardData(99.9, 159.0, "Coolmod")
    assert card_data(None, 159, "Amazon") is None
    assert card_data("no es un número", 159, "Amazon") is None
    assert card_data(99, None, None) == DealCardData(99.0, None, "")


def test_deal_card_data_and_store_name():
    deal = SimpleNamespace(current_price=Decimal("18.51"), previous_price=Decimal("29.99"),
                           store=SimpleNamespace(name="Amazon"))
    assert deal_card_data(deal) == DealCardData(18.51, 29.99, "Amazon")
    assert store_name_of(SimpleNamespace(store=None)) is None
    assert store_name_of(SimpleNamespace(store=SimpleNamespace(name=object()))) is None
    assert store_name_of(None) is None


# ── Render ───────────────────────────────────────────────────────────────────

def test_render_card_downloads_and_builds():
    bot = FakeBot()
    assert render_card(bot, "https://img/x.jpg", _data()) == b"TARJETA"
    assert bot.calls == [("download", "https://img/x.jpg")]


@pytest.mark.parametrize("image_url, data", [(None, _data()), ("https://img/x.jpg", None)])
def test_render_card_without_url_or_data(image_url, data):
    bot = FakeBot()
    assert render_card(bot, image_url, data) is None
    assert bot.calls == []


def test_render_card_when_the_photo_does_not_download():
    assert render_card(FakeBot(image=None), "https://img/x.jpg", _data()) is None


def test_render_card_never_raises():
    class Broken(FakeBot):
        def download_image(self, url, deadline=None):
            raise RuntimeError("red caída")

    assert render_card(Broken(), "https://img/x.jpg", _data()) is None


def test_render_card_disabled_by_setting(monkeypatch):
    monkeypatch.setenv("DEAL_CARD_ENABLED", "false")
    get_settings.cache_clear()
    try:
        bot = FakeBot()
        assert render_card(bot, "https://img/x.jpg", _data()) is None
        assert bot.calls == []
    finally:
        get_settings.cache_clear()


# ── Envío ────────────────────────────────────────────────────────────────────

def test_send_with_card():
    bot = FakeBot()
    assert send_deal_post(bot, text="post", entities_for=_no_entities, image_url="u", chat_id="c", card=b"T")
    assert bot.calls == [("bytes", b"T", "post")]


def test_send_without_card_uses_the_original_photo():
    bot = FakeBot()
    assert send_deal_post(bot, text="post", entities_for=_no_entities, image_url="u", chat_id="c", card=None)
    assert bot.calls == [("url", "u", "post")]


def test_rejected_card_falls_back_to_the_original_photo():
    bot = FakeBot(photo_ok=False)
    assert send_deal_post(bot, text="post", entities_for=_no_entities, image_url="u", chat_id="c", card=b"T")
    assert [c[0] for c in bot.calls] == ["bytes", "url"]


def test_unknown_delivery_is_not_resent():
    # Sin respuesta de Telegram la foto pudo llegar: no se duplica el post.
    bot = FakeBot(photo_ok=False, unknown=True)
    assert send_deal_post(bot, text="post", entities_for=_no_entities, image_url="u", chat_id="c", card=b"T")
    assert [c[0] for c in bot.calls] == ["bytes"]


# ── Copia de WhatsApp ────────────────────────────────────────────────────────

def test_whatsapp_copy_uses_the_card():
    bot = FakeBot()
    assert send_whatsapp_copy(bot, chat_id="admin", telegram_text="🍄 Chollo", image_url="u", image_bytes=b"T")
    assert bot.calls[0][0] == "bytes"


def test_whatsapp_copy_falls_back_to_the_original_photo():
    bot = FakeBot(photo_ok=False)
    assert send_whatsapp_copy(bot, chat_id="admin", telegram_text="🍄 Chollo", image_url="u", image_bytes=b"T")
    assert [c[0] for c in bot.calls] == ["bytes", "url"]


# ── /telegram/notify (panel) ─────────────────────────────────────────────────

def test_notify_publica_con_la_tarjeta_usando_precio_y_tienda_del_panel(monkeypatch):
    import io
    from unittest.mock import AsyncMock, MagicMock

    from fastapi.testclient import TestClient
    from PIL import Image

    from app.core.config import Settings, get_settings
    from app.core.database import get_db
    from app.core.security import require_admin
    from app.main import app

    monkeypatch.undo()  # tarjeta real, no la simulada del fixture

    class User:
        id = "admin-1"

    async def _admin():
        return User()

    async def _db():
        session = MagicMock()
        session.execute = AsyncMock(side_effect=RuntimeError("sin BD"))
        session.rollback = AsyncMock()
        yield session

    photo = io.BytesIO()
    Image.new("RGB", (300, 300), (10, 120, 200)).save(photo, format="PNG")
    bot = MagicMock()
    bot.download_image.return_value = photo.getvalue()
    bot.send_photo_bytes.return_value = True
    bot.last_message_id = 7

    async def _record(*_a, **_k):
        return True

    monkeypatch.setattr("app.modules.telegram.api.router.TelegramBot", lambda token: bot)
    monkeypatch.setattr("app.modules.telegram.api.router.record_safely", _record)
    app.dependency_overrides[require_admin] = _admin
    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_settings] = lambda: Settings(
        telegram_enabled=True, telegram_bot_token="tok", telegram_main_channel_id="-100main",
        telegram_admin_channel_id="-100admin", whatsapp_enabled=False,
    )
    try:
        resp = TestClient(app).post(
            "/v1/telegram/notify",
            json={"text": "🍄 Webcam\n\n🛒 https://amzn.to/x", "channel_id": "-100main",
                  "image_url": "https://img/x.jpg", "current_price": 18.51, "previous_price": 29.99,
                  "store_name": "Amazon"},
        )
    finally:
        app.dependency_overrides.clear()
    assert resp.status_code == 200, resp.text
    assert not bot.send_preformatted.called  # ni foto original ni texto suelto
    post, whatsapp = bot.send_photo_bytes.call_args_list
    assert post.kwargs["chat_id"] == "-100main"
    assert post.args[0][:2] == b"\xff\xd8"
    assert whatsapp.kwargs["chat_id"] == "-100admin" and whatsapp.args[0] == post.args[0]


def test_card_data_takes_the_post_discount():
    assert card_data(80, 100, "Amazon", 12).discount == 12
    assert card_data(80, 100, "Amazon", 0).discount is None  # se calcula
    assert card_data(80, 100, "Amazon", None).discount is None


def test_whatsapp_copy_does_not_resend_after_an_unknown_delivery():
    bot = FakeBot(photo_ok=False, unknown=True)
    assert send_whatsapp_copy(bot, chat_id="admin", telegram_text="🍄 Chollo", image_url="u", image_bytes=b"T")
    assert [c[0] for c in bot.calls] == ["bytes"]


class DoubtfulUrlBot(FakeBot):
    """La foto original (o el texto) sale, pero Telegram no llega a contestar."""

    def send_preformatted(self, text, entities, image_url=None, chat_id=None):
        super().send_preformatted(text, entities, image_url, chat_id)
        self.last_delivery_unknown = True
        return False


def test_original_photo_with_unknown_delivery_counts_as_sent():
    # Si se diera por fallida, quien publica la repetiría.
    bot = DoubtfulUrlBot()
    sent = send_deal_post(bot, text="🍄 Chollo", entities_for=_no_entities, image_url="u", chat_id="c", card=None)
    assert sent is not None
    assert [c[0] for c in bot.calls] == ["url"]


def test_whatsapp_copy_does_not_repeat_as_text_after_an_unknown_delivery():
    bot = DoubtfulUrlBot()
    assert send_whatsapp_copy(bot, chat_id="admin", telegram_text="🍄 Chollo", image_url="u")
    assert [c[1] for c in bot.calls] == ["u"]


def test_notify_card_uses_only_the_panel_prices():
    # Antes vacío en el panel: no se completa con el del chollo guardado.
    from app.modules.telegram.api.router import _notify_card_data
    from app.modules.telegram.api.schemas import TelegramNotifyRequest

    deal = SimpleNamespace(current_price=Decimal("80"), previous_price=Decimal("100"),
                           discount_percentage=20, store=SimpleNamespace(name="Amazon"))
    payload = TelegramNotifyRequest(text="x", current_price=80, previous_price=None)
    assert _notify_card_data(payload, deal) == DealCardData(80.0, None, "Amazon")
    payload = TelegramNotifyRequest(text="x", current_price=80, previous_price=100, discount_percentage=19)
    assert _notify_card_data(payload, deal).discount == 19
    # Panel antiguo sin precios: los del chollo, con su descuento.
    assert _notify_card_data(TelegramNotifyRequest(text="x"), deal) == DealCardData(80.0, 100.0, "Amazon", 20)



# ── Líneas de precio del texto (las muestra la tarjeta) ─────────────────────

POST = (
    "🍄 Webcam UGREEN\n\n"
    "💶 Precio: 18,51 € (antes 29,99 €)\n💰 Ahorro: 11,48 € | -38 %\n\n"
    "🛒 https://amzn.to/x\n\n✏️ Buena webcam\n\n🔗 Todos los chollos en nuestra web\n\n"
)
POST_SIN_PRECIO = "🍄 Webcam UGREEN\n\n🛒 https://amzn.to/x\n\n✏️ Buena webcam\n\n🔗 Todos los chollos en nuestra web\n\n"


def test_with_card_the_price_lines_are_removed():
    bot = FakeBot()
    sent = send_deal_post(bot, text=POST, entities_for=_no_entities, image_url="u", chat_id="c",
                          card=b"T", data=DealCardData(18.51, 29.99, "Amazon", 38))
    assert sent == POST_SIN_PRECIO
    assert bot.calls == [("bytes", b"T", POST_SIN_PRECIO)]


def test_without_card_a_text_without_price_gets_it_back():
    bot = FakeBot()
    sent = send_deal_post(bot, text=POST_SIN_PRECIO, entities_for=_no_entities, image_url="u", chat_id="c",
                          card=None, data=DealCardData(18.51, 29.99, "Amazon", 38))
    assert sent == POST
    assert bot.calls == [("url", "u", POST)]


def test_without_card_a_text_with_price_is_kept():
    bot = FakeBot()
    sent = send_deal_post(bot, text=POST, entities_for=_no_entities, image_url="u", chat_id="c",
                          card=None, data=DealCardData(18.51, 29.99, "Amazon", 38))
    assert sent == POST


def test_rejected_card_sends_the_original_photo_with_the_price():
    bot = FakeBot(photo_ok=False)
    sent = send_deal_post(bot, text=POST_SIN_PRECIO, entities_for=_no_entities, image_url="u", chat_id="c",
                          card=b"T", data=DealCardData(18.51, 29.99, "Amazon", 38))
    assert sent == POST
    assert [c[0] for c in bot.calls] == ["bytes", "url"]


def test_entities_are_built_for_the_text_that_is_sent():
    seen = []
    bot = FakeBot()
    send_deal_post(bot, text=POST, entities_for=lambda t: seen.append(t) or [], image_url="u", chat_id="c",
                   card=b"T", data=DealCardData(18.51, 29.99, "Amazon", 38))
    assert seen == [POST_SIN_PRECIO]


def test_failed_post_returns_none():
    class Down(FakeBot):
        def send_preformatted(self, text, entities, image_url=None, chat_id=None):
            return False

    assert send_deal_post(Down(), text=POST, entities_for=_no_entities, image_url="u", chat_id="c", card=None) is None


def test_template_omits_the_price_only_when_the_card_shows_it(monkeypatch):
    from app.modules.telegram.application.post_generator import TelegramPostGenerator

    gen = TelegramPostGenerator(ai_service=object())
    with_rebate = gen.generate_text(title="W", current_price=18.51, previous_price=29.99, affiliate_url="u")
    no_rebate = gen.generate_text(title="W", current_price=18.51, previous_price=None, affiliate_url="u")
    assert "💶" not in with_rebate and "💰" not in with_rebate
    assert "💶 Precio: 18,51 €" in no_rebate
    monkeypatch.setenv("DEAL_CARD_ENABLED", "false")
    get_settings.cache_clear()
    try:
        assert "💶 Precio: 18,51 € (antes 29,99 €)" in gen.generate_text(
            title="W", current_price=18.51, previous_price=29.99, affiliate_url="u"
        )
    finally:
        get_settings.cache_clear()


def test_whatsapp_copy_with_card_drops_its_price_lines():
    bot = FakeBot()
    wa = "🔥 *Webcam*\n\n🏷️ *Precio: 18,51 €*\n💸 *Ahorro: 11,48 €*\n\n👉 https://amzn.to/x"
    send_whatsapp_copy(bot, chat_id="admin", telegram_text="x", whatsapp_text=wa, image_bytes=b"T")
    assert bot.calls[0][2] == "🔥 *Webcam*\n\n👉 https://amzn.to/x"


# ── Reintentos ──────────────────────────────────────────────────────────────

class ScriptedBot(FakeBot):
    """Cada envío de la tarjeta toma el siguiente resultado del guion:
    True (llega), "retry" (transitorio, seguro que no llegó), "unknown"
    (sin respuesta: pudo llegar) o "reject" (4xx)."""

    def __init__(self, outcomes, *, images=None):
        super().__init__()
        self.outcomes = list(outcomes)
        self.images = list(images) if images is not None else None

    def download_image(self, url, deadline=None):
        self.calls.append(("download", url))
        return self.images.pop(0) if self.images is not None else self.image

    def send_photo_bytes(self, content, chat_id=None, caption="", entities=None, deadline=None):
        self.calls.append(("bytes", content, caption))
        outcome = self.outcomes.pop(0)
        self.last_delivery_unknown = outcome == "unknown"
        self.last_retry_after = 1.5 if outcome == "retry" else None
        self.last_error = None if outcome is True else f"error {outcome}"
        return outcome is True


@pytest.fixture(autouse=True)
def sleeps(monkeypatch):
    waits = []
    monkeypatch.setattr(deal_photo.time, "sleep", waits.append)
    return waits


def _send(bot, card=b"T"):
    return send_deal_post(bot, text=POST, entities_for=_no_entities, image_url="u", chat_id="c",
                          card=card, data=DealCardData(18.51, 29.99, "Amazon", 38))


def test_card_is_sent_after_a_transient_failure(sleeps):
    bot = ScriptedBot(["retry", True])
    assert _send(bot) == POST_SIN_PRECIO
    assert [c[0] for c in bot.calls] == ["bytes", "bytes"]
    assert sleeps == [1.5]


def test_card_rejected_with_4xx_falls_back_without_retrying(sleeps):
    bot = ScriptedBot(["reject"])
    assert _send(bot) == POST
    assert [c[0] for c in bot.calls] == ["bytes", "url"]
    assert sleeps == []


def test_card_falls_back_when_every_retry_fails(sleeps):
    bot = ScriptedBot(["retry", "retry", "retry"])
    assert _send(bot) == POST
    assert [c[0] for c in bot.calls] == ["bytes", "bytes", "bytes", "url"]
    assert sleeps == [1.5, 1.5]


def test_unknown_delivery_after_a_retry_is_not_duplicated(sleeps):
    bot = ScriptedBot(["retry", "unknown"])
    assert _send(bot) == POST_SIN_PRECIO
    assert [c[0] for c in bot.calls] == ["bytes", "bytes"]


def _warnings(caplog):
    return [r.getMessage() for r in caplog.records if r.levelname == "WARNING"]


def test_fallback_to_the_original_photo_logs_a_single_warning(sleeps, caplog):
    bot = ScriptedBot(["reject"])
    with caplog.at_level("INFO"):
        _send(bot)
    (warning,) = _warnings(caplog)
    assert "Post publicado con la foto original en vez de la tarjeta" in warning
    assert "error reject" in warning


def test_fallback_after_every_retry_logs_a_single_warning(sleeps, caplog):
    bot = ScriptedBot(["retry", "retry", "retry"])
    with caplog.at_level("INFO"):
        _send(bot)
    assert len(_warnings(caplog)) == 1


def test_unrendered_card_logs_a_single_warning(sleeps, caplog):
    bot = ScriptedBot([], images=[None] * (deal_photo.DOWNLOAD_RETRIES + 1))
    with caplog.at_level("INFO"):
        card = render_card(bot, "https://img/x.jpg", _data())
        _send(bot, card=card)
    (warning,) = _warnings(caplog)
    assert "no se pudo generar la tarjeta" in warning


class FakeClock:
    """Reloj simulado para `deal_photo.time` (y `telegram_bot.time`, el mismo
    módulo): `sleep` y cada petición hacen avanzar el tiempo."""

    def __init__(self, monkeypatch):
        self.now = 1000.0
        self.waits = []
        monkeypatch.setattr(deal_photo.time, "monotonic", lambda: self.now)
        monkeypatch.setattr(deal_photo.time, "sleep", self.sleep)

    def sleep(self, seconds):
        self.waits.append(seconds)
        self.now += seconds


class SlowBot(ScriptedBot):
    """Cada intento tarda `cost` segundos, pero respeta el plazo que recibe
    (como el cliente real, que ajusta su timeout al tiempo que queda)."""

    def __init__(self, clock, cost, outcomes=(), images=None):
        super().__init__(outcomes, images=images)
        self.clock = clock
        self.cost = cost
        self.deadlines = []

    def _spend(self, deadline):
        self.deadlines.append(deadline)
        self.clock.now += min(self.cost, max(deadline - self.clock.now, 0))

    def download_image(self, url, deadline=None):
        self._spend(deadline)
        return super().download_image(url)

    def send_photo_bytes(self, content, chat_id=None, caption="", entities=None, deadline=None):
        self._spend(deadline)
        return super().send_photo_bytes(content, chat_id, caption, entities)


@pytest.mark.parametrize("cost", [5.0, 12.0, 25.0, 60.0])
def test_card_send_never_exceeds_its_deadline(monkeypatch, cost):
    clock = FakeClock(monkeypatch)
    start = clock.now
    bot = SlowBot(clock, cost, outcomes=["retry"] * (deal_photo.CARD_SEND_RETRIES + 1))
    assert _send(bot) == POST  # al final, foto original
    assert clock.now - start <= deal_photo.CARD_SEND_BUDGET_SECONDS
    assert set(bot.deadlines) == {start + deal_photo.CARD_SEND_BUDGET_SECONDS}


def test_card_send_does_not_start_an_attempt_without_margin(monkeypatch):
    clock = FakeClock(monkeypatch)
    # 27 s el primero: quedan 3 s, menos la espera de 1,5 s no llega al margen mínimo.
    bot = SlowBot(clock, 27.0, outcomes=["retry", True])
    assert _send(bot) == POST
    assert [c[0] for c in bot.calls] == ["bytes", "url"]
    assert clock.waits == []


@pytest.mark.parametrize("cost", [3.0, 7.0, 14.0, 60.0])
def test_photo_download_never_exceeds_its_deadline(monkeypatch, cost):
    clock = FakeClock(monkeypatch)
    start = clock.now
    bot = SlowBot(clock, cost, images=[None] * (deal_photo.DOWNLOAD_RETRIES + 1))
    assert render_card(bot, "https://img/x.jpg", _data()) is None
    assert clock.now - start <= deal_photo.DOWNLOAD_BUDGET_SECONDS
    assert set(bot.deadlines) == {start + deal_photo.DOWNLOAD_BUDGET_SECONDS}


def test_real_client_adjusts_each_request_to_the_deadline(monkeypatch):
    """Con el `TelegramBot` real: cada petición agota su tiempo de conexión y
    falla de forma reintentable. Cada petición recibe un timeout que cabe en lo
    que queda de plazo y el total no lo pasa, en la descarga y en el envío."""
    import requests

    from app.modules.telegram.infrastructure import telegram_bot as tb

    clock = FakeClock(monkeypatch)
    timeouts = []

    def hang(url, **kwargs):
        connect, read = kwargs["timeout"]
        timeouts.append((clock.now, connect + read))
        clock.now += connect
        raise requests.exceptions.ConnectTimeout("no conecta")

    monkeypatch.setattr(tb.requests, "get", hang)
    monkeypatch.setattr(tb.requests, "post", hang)
    monkeypatch.setattr(tb.TelegramBot, "_is_downloadable", staticmethod(lambda url: True))
    bot = tb.TelegramBot("tok")
    monkeypatch.setattr(bot, "send_preformatted", lambda **kw: True)

    start = clock.now
    assert render_card(bot, "https://img/x.jpg", _data()) is None
    assert clock.now - start <= deal_photo.DOWNLOAD_BUDGET_SECONDS
    assert all(at + total <= start + deal_photo.DOWNLOAD_BUDGET_SECONDS for at, total in timeouts)

    start = clock.now
    timeouts.clear()
    assert _send(bot) == POST
    assert clock.now - start <= deal_photo.CARD_SEND_BUDGET_SECONDS
    assert len(timeouts) >= 2  # hubo reintento dentro del plazo
    assert all(at + total <= start + deal_photo.CARD_SEND_BUDGET_SECONDS for at, total in timeouts)


def test_real_client_failed_downloads_leave_a_single_warning(sleeps, monkeypatch, caplog):
    import requests

    from app.modules.telegram.infrastructure import telegram_bot as tb

    calls = []

    def fail(url, **kwargs):
        calls.append(url)
        raise requests.exceptions.ConnectionError("CDN caída")

    monkeypatch.setattr(tb.requests, "get", fail)
    monkeypatch.setattr(tb.TelegramBot, "_is_downloadable", staticmethod(lambda url: True))
    bot = tb.TelegramBot("tok")
    monkeypatch.setattr(bot, "send_preformatted", lambda **kw: True)
    with caplog.at_level("INFO"):
        card = render_card(bot, "https://img/x.jpg", _data())
        assert _send(bot, card=card) == POST
    assert len(calls) == deal_photo.DOWNLOAD_RETRIES + 1
    (warning,) = _warnings(caplog)
    assert "Post publicado con la foto original" in warning


# ── No duplicar el post: con el cliente real de Telegram ────────────────────

def _telegram_bot(monkeypatch, outcome):
    """`TelegramBot` real con `requests.post` simulado: `outcome` es la
    respuesta (status, cuerpo) o la excepción de cada envío de la tarjeta."""
    import json

    import requests

    from app.modules.telegram.infrastructure import telegram_bot as tb

    calls = []

    def fake_post(url, **kwargs):
        calls.append(url.rsplit("/", 1)[-1])
        if isinstance(outcome, BaseException):
            raise outcome
        status, body = outcome
        resp = requests.Response()
        resp.status_code = status
        resp._content = json.dumps(body).encode()
        return resp

    monkeypatch.setattr(tb.requests, "post", fake_post)
    bot = tb.TelegramBot("tok")
    original = []
    monkeypatch.setattr(bot, "send_preformatted", lambda **kw: original.append(kw) or True)
    return bot, calls, original


def _transport_errors():
    import requests
    from urllib3.exceptions import ProtocolError

    return {
        "broken_pipe": requests.exceptions.ConnectionError(ProtocolError("Connection aborted.", BrokenPipeError())),
        "unknown_transport": requests.exceptions.ConnectionError("transporte desconocido"),
        "read_timeout": requests.exceptions.ReadTimeout("sin respuesta"),
    }


@pytest.mark.parametrize(
    "outcome",
    [
        (502, {"ok": False, "description": "Bad Gateway"}),
        (500, {"ok": False, "description": "Internal Server Error"}),
        _transport_errors()["unknown_transport"],
        _transport_errors()["read_timeout"],
    ],
    ids=["502", "500", "transporte_desconocido", "read_timeout"],
)
def test_doubtful_delivery_neither_retries_nor_sends_the_original_photo(sleeps, monkeypatch, outcome):
    bot, calls, original = _telegram_bot(monkeypatch, outcome)
    assert _send(bot) == POST_SIN_PRECIO
    assert calls == ["sendPhoto"]
    assert original == []
    assert sleeps == []


@pytest.mark.parametrize("retryable", [True, False])
def test_broken_pipe_follows_the_reset_switch(sleeps, monkeypatch, retryable):
    from app.modules.telegram.infrastructure import telegram_bot as tb

    monkeypatch.setattr(tb, "RESET_IS_RETRYABLE", retryable)
    bot, calls, original = _telegram_bot(monkeypatch, _transport_errors()["broken_pipe"])
    _send(bot)
    if retryable:  # se reintenta y, si nunca sale, foto original
        assert calls == ["sendPhoto"] * (deal_photo.CARD_SEND_RETRIES + 1)
        assert len(original) == 1
    else:  # entrega dudosa: un solo intento y nada más
        assert calls == ["sendPhoto"]
        assert original == []


def test_explicit_4xx_rejection_sends_the_original_photo_once(sleeps, monkeypatch):
    bot, calls, original = _telegram_bot(
        monkeypatch, (400, {"ok": False, "description": "Bad Request: PHOTO_INVALID_DIMENSIONS"})
    )
    assert _send(bot) == POST
    assert calls == ["sendPhoto"]
    assert len(original) == 1


def test_render_card_retries_the_photo_download(sleeps):
    bot = ScriptedBot([], images=[None, b"foto"])
    assert render_card(bot, "https://img/x.jpg", _data()) == b"TARJETA"
    assert [c[0] for c in bot.calls] == ["download", "download"]
    assert sleeps == [deal_photo.DOWNLOAD_RETRY_SECONDS]


def test_render_card_gives_up_after_the_download_retries(sleeps):
    bot = ScriptedBot([], images=[None] * (deal_photo.DOWNLOAD_RETRIES + 1))
    assert render_card(bot, "https://img/x.jpg", _data()) is None
    assert len(bot.calls) == deal_photo.DOWNLOAD_RETRIES + 1
