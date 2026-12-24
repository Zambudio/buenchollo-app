"""Ningún secreto llega al registro ni a Sentry, lo escriba quien lo escriba
(`httpx` y `urllib3` incluyen la URL entera). Todas las claves son inventadas y
ninguna petición sale de este equipo."""
import io
import json
import logging
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import quote, quote_plus

import httpx
import pytest
import requests
import sentry_sdk
from sentry_sdk.transport import Transport

from app.core import logging as app_logging
from app.core import redaction
from app.core import sentry as app_sentry
from app.core.config import Settings
from app.modules.affiliates.infrastructure.awin_client import ALLOWED_HOSTS as AWIN_HOSTS, AwinClient
from app.modules.affiliates.infrastructure.http import SafeHttp
from app.modules.affiliates.infrastructure.tradedoubler_client import (
    ALLOWED_HOSTS as TD_HOSTS,
    TradedoublerClient,
)
from app.modules.telegram.infrastructure import telegram_bot

FEED_KEY = "CLAVEFEEDINVENTADA01"
TD_TOKEN = "b" * 40
BOT_TOKEN = "123456789:TOKEN-inventado_para_las_pruebas"
SECRET_SUFFIXES = ("_token", "_key", "_secret", "_password", "_dsn")
SECRET_FIELDS = sorted(n for n in Settings.model_fields if n.endswith(SECRET_SUFFIXES))
_LEVEL_LOGGERS = ("apscheduler", "httpx", "httpcore", "urllib3")


@pytest.fixture(autouse=True)
def _restore_logging():
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    levels = {n: logging.getLogger(n).level for n in _LEVEL_LOGGERS}
    yield
    app_logging.stop_logging()
    root.handlers = handlers
    root.setLevel(level)
    for name, value in levels.items():
        logging.getLogger(name).setLevel(value)


@pytest.fixture
def use_settings(monkeypatch):
    """La redacción por valor lee estos ajustes en vez de los del entorno."""

    def _use(**kw):
        settings = Settings(_env_file=None, **{"telegram_enabled": True, **kw})
        monkeypatch.setattr(redaction, "get_settings", lambda: settings)
        redaction._secret_values.cache_clear()
        return settings

    yield _use
    redaction._secret_values.cache_clear()


def _output(buffer: io.StringIO) -> str:
    app_logging.stop_logging()
    return buffer.getvalue()


# ── Clientes de afiliación con el registro real ──────────────────────────────

@pytest.mark.parametrize("level", ["INFO", "DEBUG"])
def test_la_clave_de_awin_no_llega_al_registro(level, tmp_path):
    http = SafeHttp(AWIN_HOSTS, transport=httpx.MockTransport(lambda r: httpx.Response(200, text="Feed ID\n")))
    client = AwinClient(Settings(awin_publisher_id="1", awin_feed_api_key=FEED_KEY), http=http)
    out = io.StringIO()
    app_logging.configure_logging(level, "json", out)

    client.feed_list()
    client.download_feed(
        f"https://productdata.awin.com/datafeed/download/apikey/{FEED_KEY}/fid/1/", tmp_path / "feed"
    )

    text = _output(out)
    # Las líneas siguen saliendo: es la redacción, y no el nivel, lo que protege.
    assert text.count("HTTP Request: GET") == 2
    assert FEED_KEY not in text


def test_el_token_de_tradedoubler_no_llega_al_registro():
    http = SafeHttp(TD_HOSTS, transport=httpx.MockTransport(lambda r: httpx.Response(200, json={})))
    client = TradedoublerClient(Settings(tradedoubler_products_token=TD_TOKEN), http=http)
    out = io.StringIO()
    app_logging.configure_logging("INFO", "json", out)

    client.product_feeds()
    client.search_products("1", ean="123")

    text = _output(out)
    assert text.count("HTTP Request: GET") == 2
    assert TD_TOKEN not in text


def test_la_linea_de_httpx_sigue_diciendo_a_que_motor_de_ia_va_la_llamada():
    out = io.StringIO()
    app_logging.configure_logging("INFO", "json", out)
    with httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200))) as client:
        client.post("http://127.0.0.1:20128/v1/chat/completions")
    line = json.loads(_output(out))
    assert line["logger"] == "httpx"
    assert line["msg"].startswith("HTTP Request: POST http://127.0.0.1:20128/v1/chat/completions")


def test_httpcore_y_urllib3_solo_avisan_aunque_se_depure():
    app_logging.configure_logging("DEBUG", stream=io.StringIO())
    assert not logging.getLogger("httpcore.http11").isEnabledFor(logging.INFO)
    assert not logging.getLogger("urllib3.connectionpool").isEnabledFor(logging.INFO)


# ── Trazas y extras ──────────────────────────────────────────────────────────

def _http_status_error():
    request = httpx.Request("GET", f"https://api.example.com/x?token={TD_TOKEN}")
    httpx.Response(401, request=request).raise_for_status()


def _requests_error():
    raise requests.ConnectionError(f"Max retries exceeded with url: /bot{BOT_TOKEN}/sendMessage")


@pytest.mark.parametrize("fmt", ["json", "text"])
@pytest.mark.parametrize("fail", [_http_status_error, _requests_error])
def test_las_trazas_y_los_extras_salen_sin_secretos(fmt, fail):
    out = io.StringIO()
    app_logging.configure_logging("INFO", fmt, out)
    try:
        fail()
    except Exception as exc:
        logging.getLogger("app.test").exception(
            "fallo: %s", exc, extra={"deal_id": 7, "peticion": {"urls": [f"/bot{BOT_TOKEN}/getMe"]}}
        )
    text = _output(out)
    assert TD_TOKEN not in text and BOT_TOKEN not in text
    assert "Traceback" in text
    if fmt == "json":
        [line] = [json.loads(raw) for raw in text.splitlines()]
        assert line["deal_id"] == 7
        assert line["peticion"] == {"urls": ["/bot***/getMe"]}


def test_un_secreto_con_comillas_y_barras_no_rompe_el_json(use_settings):
    password = 'cla"ve\\con/raros ñ&'
    use_settings(smtp_password=password)
    out = io.StringIO()
    app_logging.configure_logging("INFO", "json", out)
    logging.getLogger("app.test").info("a %s b %r c %s", password, password, json.dumps({"x": password}))
    line = json.loads(_output(out))
    assert line["msg"].count("***") == 3
    assert "raros" not in line["msg"]


# ── Por valor: todos los secretos de Settings ────────────────────────────────

@pytest.mark.parametrize("field", SECRET_FIELDS)
def test_ningun_secreto_de_settings_sobrevive(field, use_settings):
    value = f"valor+inventado/{field}=="
    use_settings(**{field: value})
    for form in (value, quote(value), quote(value, safe=""), quote_plus(value)):
        assert redaction.redact(f"antes {form} después") == "antes *** después"


def test_hay_secretos_que_comprobar():
    assert {"supabase_key", "telegram_bot_token", "smtp_password", "sentry_dsn"} <= set(SECRET_FIELDS)


def test_la_clave_de_la_base_de_datos_no_sobrevive(use_settings):
    use_settings(database_url="postgresql+asyncpg://usuario:clave%40inventada@servidor:6543/bd")
    assert redaction.redact("clave%40inventada y clave@inventada") == "*** y ***"


def test_un_valor_corto_no_borra_palabras_corrientes(use_settings):
    use_settings(ai_api_key="local")
    assert redaction.redact("modelo local") == "modelo local"


# ── Por forma: lo que no está en el .env ─────────────────────────────────────

@pytest.mark.parametrize(
    "text, expected",
    [
        (f"https://api.telegram.org/bot{BOT_TOKEN}/getMe", "https://api.telegram.org/bot***/getMe"),
        ("/download/apikey/XYZ123/fid/1", "/download/apikey/***/fid/1"),
        ("/publisher/31/XYZ123/1/feedList", "/publisher/31/***/1/feedList"),
        ("?access_token=XYZ123&fields=id", "?access_token=***&fields=id"),
        ("refresh_token=XYZ123 client_secret=XYZ123", "refresh_token=*** client_secret=***"),
        ("api_key=XYZ123&password=XYZ123", "api_key=***&password=***"),
        ('{"access_token": "XYZ123", "expires_in": 5}', '{"access_token": "***", "expires_in": 5}'),
        ("Authorization: Bearer abc.DEF-123_x", "Authorization: Bearer ***"),
        ("postgresql://usuario:clave@servidor/bd", "postgresql://usuario:***@servidor/bd"),
        ("token IGAA" + "x1" * 20 + " caducado", "token *** caducado"),
        ("token EAA" + "x1" * 20 + " caducado", "token *** caducado"),
        ("Incorrect API key provided: sk-proj-****abcd.", "Incorrect API key provided: ***."),
    ],
)
def test_formas_conocidas(text, expected):
    assert redaction.redact(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "https://buenchollotech.com/chollo/sk-hynix-platinum-p41-2tb",
        "tokens=512, max_tokens: 900",
        "http://192.168.0.10:20128/v1/chat/completions",
        "GET /v1/deals?page=2&category=portatiles 200",
    ],
)
def test_lo_que_no_es_secreto_queda_igual(text):
    assert redaction.redact(text) == text


def test_mask_emails():
    assert redaction.mask_emails("persona.larga@example.com") == "p***@example.com"
    assert redaction.mask_emails("{'persona@example.com': (550, b'no')}") == "{'p***@example.com': (550, b'no')}"
    assert redaction.mask_emails("sin correo") == "sin correo"


# ── Sentry ───────────────────────────────────────────────────────────────────

class _MemoryTransport(Transport):
    sent: list[str] = []

    def capture_envelope(self, envelope):
        self.sent.append(envelope.serialize().decode("utf-8", "replace"))


@pytest.fixture
def sentry_events(monkeypatch):
    """`init_sentry` con sus opciones reales y un transporte en memoria."""
    real_init = sentry_sdk.init
    monkeypatch.setattr(_MemoryTransport, "sent", [])
    monkeypatch.setattr(app_sentry.sentry_sdk, "init", lambda **kw: real_init(transport=_MemoryTransport, **kw))
    with sentry_sdk.isolation_scope():
        assert app_sentry.init_sentry(
            Settings(sentry_dsn="https://publica@sentry.example/1", sentry_traces_sample_rate=1.0)
        )
        yield _MemoryTransport.sent
    sentry_sdk.get_global_scope().set_client(None)


@pytest.fixture
def telegram_400(monkeypatch):
    """Telegram de mentira en un puerto libre: responde siempre 400."""

    class _Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            self.send_response(400)
            self.end_headers()
            self.wfile.write(b'{"ok": false, "description": "Bad Request"}')

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(
        telegram_bot, "_BASE", f"http://127.0.0.1:{server.server_port}/bot{{token}}/{{method}}"
    )
    yield
    server.shutdown()
    server.server_close()


def test_sentry_no_recibe_el_token_de_telegram(sentry_events, telegram_400):
    logging.getLogger().setLevel(logging.INFO)
    with sentry_sdk.start_transaction(name="prueba"):
        telegram_bot.TelegramBot(BOT_TOKEN)._post("sendMessage", "prueba", json={}, timeout=5)
        try:
            _requests_error()
        except requests.ConnectionError:
            logging.getLogger("app.test").exception("fallo")
    sentry_sdk.flush()

    text = "\n".join(sentry_events)
    # Hay migas y transacción de la petición, ya sin el token.
    assert "/bot***/sendMessage" in text
    assert '"type":"transaction"' in text.replace(" ", "")
    assert BOT_TOKEN not in text and BOT_TOKEN.split(":")[1] not in text
    assert '"vars"' not in text
