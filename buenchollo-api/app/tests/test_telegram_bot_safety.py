"""Seguridad del cliente de Telegram: el token no se filtra y la descarga de
imágenes no puede apuntar a la red interna (SSRF)."""
import json
import logging
import socket
import threading
from unittest.mock import MagicMock, patch

import pytest
import requests

from app.modules.telegram.application import deal_photo
from app.modules.telegram.application.whatsapp_copy import send_whatsapp_copy
from app.modules.telegram.infrastructure import telegram_bot as tb
from app.modules.telegram.infrastructure.telegram_bot import TelegramBot

TOKEN = "123456:SECRET-TOKEN-ABC"


def _connection_error() -> requests.ConnectionError:
    return requests.ConnectionError(
        f"HTTPSConnectionPool(host='api.telegram.org', port=443): "
        f"Max retries exceeded with url: /bot{TOKEN}/sendMessage"
    )


def test_error_de_conexion_no_expone_el_token(caplog):
    bot = TelegramBot(TOKEN, default_chat_id="@canal")
    with patch.object(tb.requests, "post", side_effect=_connection_error()), caplog.at_level(logging.DEBUG):
        assert bot.send_preformatted("hola", entities=[]) is False

    assert TOKEN not in (bot.last_error or "")
    assert "<token>" in (bot.last_error or "")
    assert TOKEN not in caplog.text


def test_aviso_admin_fallido_no_expone_el_token(caplog):
    bot = TelegramBot(TOKEN, default_chat_id="@admin")
    with patch.object(tb.requests, "post", side_effect=_connection_error()), caplog.at_level(logging.DEBUG):
        assert bot.send_admin_notification("aviso") is False

    assert TOKEN not in caplog.text


def test_descarga_de_imagen_rechaza_ip_interna():
    with patch.object(tb.requests, "get") as get:
        assert TelegramBot._download_image("http://192.168.1.10/foto.jpg") is None
        get.assert_not_called()


def test_descarga_de_imagen_rechaza_esquemas_no_http():
    with patch.object(tb.requests, "get") as get:
        assert TelegramBot._download_image("file:///etc/passwd") is None
        get.assert_not_called()


def _response(*, status=200, headers=None, chunks=(b"img",), redirect=False):
    resp = MagicMock()
    resp.__enter__.return_value = resp
    resp.__exit__.return_value = None
    resp.ok = 200 <= status < 400
    resp.is_redirect = redirect
    resp.headers = headers or {"content-type": "image/png"}
    resp.iter_content.return_value = iter(chunks)
    return resp


def test_redireccion_a_ip_interna_se_bloquea_antes_de_seguirla():
    redirect = _response(status=302, redirect=True, headers={"location": "http://10.0.0.5/secreto"})
    with (
        patch.object(tb, "resolves_to_private_ip", side_effect=lambda url: "10.0.0.5" in url),
        patch.object(tb.requests, "get", return_value=redirect) as get,
    ):
        assert TelegramBot._download_image("https://cdn.example.com/foto.png") is None
    assert get.call_count == 1


def test_imagen_demasiado_grande_se_descarta():
    big = _response(chunks=[b"x" * (tb.MAX_IMAGE_BYTES // 2 + 1)] * 2)
    with (
        patch.object(tb, "resolves_to_private_ip", return_value=False),
        patch.object(tb.requests, "get", return_value=big),
    ):
        assert TelegramBot._download_image("https://cdn.example.com/foto.png") is None


def test_imagen_valida_se_descarga():
    ok = _response(chunks=[b"abc", b"def"], headers={"content-type": "image/webp; q=1"})
    with (
        patch.object(tb, "resolves_to_private_ip", return_value=False),
        patch.object(tb.requests, "get", return_value=ok),
    ):
        assert TelegramBot._download_image("https://cdn.example.com/foto.webp") == (b"abcdef", "image/webp")


def test_la_cookie_de_una_redireccion_se_envia_en_el_siguiente_salto():
    # Coolmod: 307 a la misma URL fijando una cookie; sin ella, bucle de redirecciones.
    jar = requests.cookies.RequestsCookieJar()
    jar.set("bm", "1", domain="cdn.example.com", path="/")
    redirect = _response(status=307, redirect=True, headers={"location": "https://cdn.example.com/foto.png"})
    redirect.cookies = jar
    ok = _response(chunks=[b"img"], headers={"content-type": "image/jpeg"})
    sent = []

    def fake_get(url, **kwargs):
        sent.append(dict(kwargs["cookies"]))
        return redirect if len(sent) == 1 else ok

    with (
        patch.object(tb, "resolves_to_private_ip", return_value=False),
        patch.object(tb.requests, "get", side_effect=fake_get),
    ):
        assert TelegramBot._download_image("https://cdn.example.com/foto.png") == (b"img", "image/jpeg")
    assert sent == [{}, {"bm": "1"}]


def test_las_cookies_no_pasan_a_otro_host():
    jar = requests.cookies.RequestsCookieJar()
    jar.set("sesion", "1", domain="cdn.example.com", path="/")
    redirect = _response(status=302, redirect=True, headers={"location": "https://otro.example.org/foto.png"})
    redirect.cookies = jar
    ok = _response(chunks=[b"img"], headers={"content-type": "image/jpeg"})
    sent = []

    def fake_get(url, **kwargs):
        sent.append(dict(kwargs["cookies"]))
        return redirect if len(sent) == 1 else ok

    with (
        patch.object(tb, "resolves_to_private_ip", return_value=False),
        patch.object(tb.requests, "get", side_effect=fake_get),
    ):
        assert TelegramBot._download_image("https://cdn.example.com/foto.png") is not None
    assert sent == [{}, {}]


@pytest.mark.parametrize(
    ("error", "unknown"),
    [
        (requests.exceptions.ReadTimeout("sin respuesta"), True),  # la petición salió
        (requests.exceptions.ChunkedEncodingError("cortada"), True),
        (requests.exceptions.ConnectTimeout("no conecta"), False),  # no llegó a salir
        (requests.exceptions.ConnectionError("transporte desconocido"), True),  # en duda: no se reenvía
    ],
)
def test_entrega_dudosa_solo_si_la_peticion_pudo_llegar(error, unknown):
    bot = TelegramBot("tok")
    with patch.object(tb.requests, "post", side_effect=error):
        assert bot.send_photo_bytes(b"jpg", chat_id="-100") is False
    assert bot.last_delivery_unknown is unknown


def _aborted(cause):
    # Así envuelve requests un corte de la conexión: ProtocolError de urllib3 con la causa dentro.
    from urllib3.exceptions import ProtocolError

    return requests.exceptions.ConnectionError(ProtocolError("Connection aborted.", cause))


def _no_connection():
    # DNS o conexión rechazada: MaxRetryError de urllib3 con NewConnectionError como motivo.
    from urllib3.exceptions import MaxRetryError, NewConnectionError

    reason = NewConnectionError(None, "Failed to resolve 'api.telegram.org'")
    return requests.exceptions.ConnectionError(MaxRetryError(None, "/sendPhoto", reason))


RESET = _aborted(ConnectionResetError(104, "Connection reset by peer"))
BROKEN_PIPE = _aborted(BrokenPipeError(32, "Broken pipe"))


@pytest.mark.parametrize(
    ("error", "unknown", "retry"),
    [
        # Seguro que no salió: se reintenta.
        (requests.exceptions.ConnectTimeout("no conecta"), False, True),
        (_no_connection(), False, True),
        # Pudo llegar: entrega dudosa, ni reintento ni foto original.
        (_aborted(tb.RemoteDisconnected("cerró sin responder")), True, False),
        (requests.exceptions.ReadTimeout("sin respuesta"), True, False),
        (requests.exceptions.ChunkedEncodingError("cortada"), True, False),
        (requests.exceptions.ConnectionError("transporte desconocido"), True, False),
        (requests.exceptions.SSLError("handshake"), True, False),
        (RuntimeError("inesperado"), True, False),
    ],
)
def test_reintento_solo_si_es_seguro_que_no_llego(error, unknown, retry):
    bot = TelegramBot("tok")
    with patch.object(tb.requests, "post", side_effect=error):
        assert bot.send_photo_bytes(b"jpg", chat_id="-100") is False
    assert bot.last_delivery_unknown is unknown
    assert (bot.last_retry_after is not None) is retry


@pytest.mark.parametrize("error", [RESET, BROKEN_PIPE])
@pytest.mark.parametrize("retryable", [True, False])
def test_reset_y_tuberia_rota_segun_el_interruptor(monkeypatch, error, retryable):
    # RESET_IS_RETRYABLE decide en un solo sitio: reintento o entrega dudosa.
    monkeypatch.setattr(tb, "RESET_IS_RETRYABLE", retryable)
    bot = TelegramBot("tok")
    with patch.object(tb.requests, "post", side_effect=error):
        assert bot.send_photo_bytes(b"jpg", chat_id="-100") is False
    assert bot.last_delivery_unknown is not retryable
    assert (bot.last_retry_after is not None) is retryable


def test_envio_de_la_tarjeta_con_tiempo_de_conexion_corto():
    bot = TelegramBot("tok")
    with patch.object(tb.requests, "post", side_effect=requests.exceptions.ConnectTimeout("x")) as post:
        bot.send_photo_bytes(b"jpg", chat_id="-100")
    connect, _read = post.call_args.kwargs["timeout"]
    assert connect <= 5


@pytest.mark.parametrize(
    ("status", "body", "unknown", "retry_after"),
    [
        (429, {"ok": False, "description": "Too Many Requests", "parameters": {"retry_after": 3}}, False, 3.0),
        (429, {"ok": False, "parameters": {"retry_after": 60}}, False, None),  # demasiado: rechazo
        (502, {"ok": False, "description": "Bad Gateway"}, True, None),  # pudo procesarla: dudosa
        (500, {"ok": False, "description": "Internal Server Error"}, True, None),
        (400, {"ok": False, "description": "Bad Request: PHOTO_INVALID_DIMENSIONS"}, False, None),
    ],
)
def test_reintento_segun_la_respuesta_de_telegram(status, body, unknown, retry_after):
    resp = requests.Response()
    resp.status_code = status
    resp._content = json.dumps(body).encode()
    bot = TelegramBot("tok")
    with patch.object(tb.requests, "post", return_value=resp):
        assert bot.send_photo_bytes(b"jpg", chat_id="-100") is False
    assert bot.last_delivery_unknown is unknown
    assert bot.last_retry_after == retry_after


# ── El mismo mensaje no puede salir dos veces ────────────────────────────────


def _answer(status, body=None):
    resp = MagicMock(status_code=status, ok=status < 400)
    resp.json.return_value = body or ({"result": {"message_id": 7}} if status < 400 else {"description": "no"})
    return resp


def _send_with_photo(bot, method):
    if method == "send_preformatted":
        return bot.send_preformatted("hola", entities=[], image_url="https://img/x.jpg", chat_id="-100")
    return bot.send_deal("Ratón", 10, "https://tienda/x", image_url="https://img/x.jpg", chat_id="-100")


@pytest.mark.parametrize("method", ["send_preformatted", "send_deal"])
@pytest.mark.parametrize(
    ("first", "posts", "ok", "unknown"),
    [
        # Pudo llegar: ni se reenvía por URL ni se da por fallido sin más.
        (requests.exceptions.ReadTimeout("sin respuesta"), 1, False, True),
        (_aborted(tb.RemoteDisconnected("cerró sin responder")), 1, False, True),
        (_answer(502), 1, False, True),
        # Telegram rechazó el archivo, o seguro que no llegó: se prueba con la URL.
        (_answer(400), 2, True, False),
        (requests.exceptions.ConnectTimeout("no conecta"), 2, True, False),
    ],
)
def test_la_foto_solo_se_reenvia_por_url_si_no_pudo_llegar(method, first, posts, ok, unknown):
    bot = TelegramBot("tok")
    with (
        patch.object(TelegramBot, "_download_image", return_value=(b"jpg", "image/jpeg")),
        patch.object(tb.requests, "post", side_effect=[first, _answer(200)]) as post,
    ):
        assert _send_with_photo(bot, method) is ok
    assert post.call_count == posts
    assert bot.last_delivery_unknown is unknown


@pytest.mark.parametrize("image", [None, "https://img/x.jpg"])
@pytest.mark.parametrize("method", ["send_preformatted", "send_deal"])
def test_texto_y_foto_por_url_tambien_marcan_la_entrega_dudosa(method, image):
    bot = TelegramBot("tok")
    args = {"send_preformatted": ("hola", []), "send_deal": ("Ratón", 10, "https://tienda/x")}[method]
    for error, unknown in ((requests.exceptions.ReadTimeout("sin respuesta"), True), (_no_connection(), False)):
        with (
            patch.object(TelegramBot, "_download_image", return_value=None),
            patch.object(tb.requests, "post", side_effect=error) as post,
        ):
            assert getattr(bot, method)(*args, image_url=image, chat_id="-100") is False
        assert post.call_count == 1
        assert bot.last_delivery_unknown is unknown


# ── Fallo al establecer TLS y conexión reiniciada ────────────────────────────


@pytest.fixture
def broken_tls(monkeypatch):
    """Un servidor local que contesta basura al saludo TLS; devuelve cuántas veces le llamaron."""
    calls = []
    server = socket.create_server(("127.0.0.1", 0))

    def serve():
        while True:
            try:
                client, _ = server.accept()
            except OSError:
                return
            calls.append(1)
            with client:
                client.recv(10)
                client.sendall(b"esto no es tls" * 5)

    threading.Thread(target=serve, daemon=True).start()
    monkeypatch.setattr(tb, "_BASE", f"https://127.0.0.1:{server.getsockname()[1]}/{{method}}")
    monkeypatch.setattr(TelegramBot, "_download_image", lambda *a, **k: (b"jpg", "image/jpeg"))
    monkeypatch.setattr(deal_photo.time, "sleep", lambda seconds: None)
    yield calls
    server.close()


def _post(bot, card, automatic=False):
    return deal_photo.send_deal_post(
        bot, text="🍄 Chollo", entities_for=lambda text: [], image_url="https://img/x.jpg", chat_id="-100",
        card=card, card_only=automatic,
    )


@pytest.mark.parametrize("way", ["tarjeta", "foto original", "envío rápido"])
def test_un_fallo_al_establecer_tls_es_que_no_llego(broken_tls, way):
    bot = TelegramBot("tok")
    if way == "envío rápido":
        assert _send_with_photo(bot, "send_deal") is False
    else:
        assert _post(bot, b"jpg" if way == "tarjeta" else None) is None
    assert broken_tls and bot.last_delivery_unknown is False


@pytest.mark.parametrize(("automatic", "posts"), [(True, 1), (False, 2)])
def test_conexion_reiniciada_no_se_repite_en_lo_automatico(monkeypatch, automatic, posts):
    monkeypatch.setattr(deal_photo.time, "sleep", lambda seconds: None)
    with patch.object(tb.requests, "post", side_effect=[RESET, _answer(200)]) as post:
        assert _post(TelegramBot("tok"), b"jpg", automatic) is not None
    assert post.call_count == posts


@pytest.mark.parametrize(("automatic", "posts"), [(True, 1), (False, 2)])
def test_copia_de_whatsapp_con_conexion_reiniciada(automatic, posts):
    with patch.object(tb.requests, "post", side_effect=[RESET, _answer(200)]) as post:
        assert send_whatsapp_copy(
            TelegramBot("tok"), chat_id="-100", telegram_text="🍄 Chollo", image_bytes=b"jpg", automatic=automatic,
        )
    assert post.call_count == posts
