"""Publicación automática en el Canal de WhatsApp (módulo `whatsapp`)."""

import asyncio
import io
import socket
import threading
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest
import requests
from fastapi.testclient import TestClient
from PIL import Image
from urllib3.exceptions import MaxRetryError, NewConnectionError, ProtocolError

from app.core.config import Settings
from app.modules.whatsapp.application import publisher as pub
from app.modules.whatsapp.application.queue import goes_to_whatsapp, queue_whatsapp_post, to_jpeg
from app.modules.whatsapp.domain.models import WhatsAppPost
from app.modules.whatsapp.domain.text import channel_text
from app.modules.whatsapp.infrastructure.gateway_client import GatewayError, GatewayStatus, WhatsAppGatewayClient

NOW = datetime(2026, 11, 26, 12, 0, tzinfo=timezone.utc)  # 13:00 en Madrid
JID = "120363401234567890@newsletter"

POST = (
    "🍄 Webcam UGREEN 2K\n\n"
    "💶 29,99 € | -40 %\n\n"
    "💰 Ahorras 20 €\n\n"
    "🛒 https://amzn.to/abc\n\n"
    "⚠️ Finaliza el 30 de noviembre\n\n"
    "🔗 Todos los chollos en nuestra web\n\n"
    "#Webcams #Perifericos\n"
)


def _settings(**kw):
    base = dict(
        whatsapp_enabled=True, whatsapp_gateway_token="t" * 32, whatsapp_channel=JID,
        whatsapp_channels="main,admin", whatsapp_min_interval_minutes=20, whatsapp_daily_limit=15,
        telegram_main_channel_id="-100main", telegram_admin_channel_id="-100admin", telegram_enabled=True,
    )
    return Settings(**{**base, **kw})


def _jpeg(size=(800, 600), mode="RGB", fmt="JPEG") -> bytes:
    out = io.BytesIO()
    Image.new(mode, size, (200, 30, 30) if mode == "RGB" else (200, 30, 30, 128)).save(out, format=fmt)
    return out.getvalue()


@pytest.fixture(autouse=True)
def _clean_state():
    pub._resolved_jid.clear()
    pub._last_alert.clear()
    pub._connecting = False
    yield
    pub._resolved_jid.clear()
    pub._last_alert.clear()


# ── Texto ────────────────────────────────────────────────────────────────────

def _wa(text):
    from app.modules.telegram.application.whatsapp_formatter import to_whatsapp_text

    return to_whatsapp_text(text)  # lo que manda Telegram en `whatsapp_text`


def test_texto_con_tarjeta_sin_lineas_de_precio_ni_hashtags():
    text = channel_text(POST, edited=_wa(POST), with_card=True)
    assert text.startswith("🔥 *Webcam UGREEN 2K*")
    assert "29,99" not in text and "Ahorras" not in text
    assert "👉 https://amzn.to/abc" in text
    assert "https://buenchollotech.com/whatsapp" in text
    assert "#Webcams" not in text


def test_texto_sin_tarjeta_conserva_el_precio():
    text = channel_text(POST, edited=_wa(POST), with_card=False)
    assert "🏷️ *29,99 € | -40 %*" in text and "💸 *Ahorras 20 €*" in text


def test_manda_el_texto_editado_en_el_panel():
    assert channel_text(POST, edited="Texto a mano 👉 https://x", with_card=True) == "Texto a mano 👉 https://x"


def test_to_jpeg_convierte_png_con_transparencia_y_limita_el_tamano():
    out = to_jpeg(_jpeg((3200, 1600), mode="RGBA", fmt="PNG"))
    with Image.open(io.BytesIO(out)) as img:
        assert img.format == "JPEG" and img.size == (1600, 800)
    assert to_jpeg(b"no es una imagen") is None and to_jpeg(None) is None


@pytest.mark.parametrize("channels, channel, expected", [
    ("main,admin", "-100main", True), ("main,admin", "-100admin", True),
    ("main", "-100admin", False), ("main", "-100otro", False), ("main", "", False),
])
def test_canales_que_cuentan(channels, channel, expected):
    assert goes_to_whatsapp(channel, _settings(whatsapp_channels=channels)) is expected


# ── Cola ─────────────────────────────────────────────────────────────────────

class _Nested:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


def _queue_session(existing=False):
    session = MagicMock()
    session.begin_nested.return_value = _Nested()
    session.add = MagicMock()
    session.flush = AsyncMock()
    result = MagicMock()
    result.first.return_value = ("x",) if existing else None
    session.execute = AsyncMock(return_value=result)
    return session


@pytest.mark.asyncio
async def test_encola_con_la_tarjeta_y_un_margen_aleatorio():
    session = _queue_session()
    ok = await queue_whatsapp_post(
        session, _settings(), deal_id="d1", telegram_text=POST, whatsapp_text=_wa(POST), card=b"CARD",
        image_url="u", now=NOW,
    )
    assert ok
    post = session.add.call_args.args[0]
    assert isinstance(post, WhatsAppPost)
    assert post.image == b"CARD" and post.deal_id == "d1" and "Ahorras" not in post.text
    assert timedelta(seconds=45) <= post.not_before - NOW <= timedelta(seconds=180)


@pytest.mark.asyncio
async def test_sin_tarjeta_usa_la_foto_original():
    session = _queue_session()
    ok = await queue_whatsapp_post(
        session, _settings(), deal_id=None, telegram_text=POST, whatsapp_text=_wa(POST), card=None,
        image_url="u", download=lambda url: _jpeg(), now=NOW,
    )
    post = session.add.call_args.args[0]
    assert ok and post.image[:2] == b"\xff\xd8" and "29,99" in post.text


@pytest.mark.asyncio
async def test_no_repite_un_chollo_que_ya_esta_en_el_canal():
    session = _queue_session(existing=True)
    ok = await queue_whatsapp_post(session, _settings(), deal_id="d1", telegram_text=POST, card=b"C", image_url=None)
    assert ok is False and not session.add.called


@pytest.mark.asyncio
async def test_si_el_dueno_lo_publica_otra_vez_si_se_repite():
    session = _queue_session(existing=True)
    assert await queue_whatsapp_post(
        session, _settings(), deal_id="d1", telegram_text=POST, card=b"C", image_url=None, repeat=True
    )
    assert session.add.called


@pytest.mark.asyncio
async def test_apagado_no_encola_y_un_fallo_nunca_lanza():
    assert await queue_whatsapp_post(
        _queue_session(), _settings(whatsapp_enabled=False), deal_id="d1", telegram_text=POST, card=b"C", image_url=None
    ) is False
    broken = _queue_session()
    broken.execute = AsyncMock(side_effect=RuntimeError("BD caída"))
    assert await queue_whatsapp_post(broken, _settings(), deal_id="d1", telegram_text=POST, card=b"C", image_url=None) is False


@pytest.mark.asyncio
@pytest.mark.parametrize("channel, enabled, queued", [
    ("-100main", True, True), ("-100admin", True, True), ("-100otro", True, False), ("-100main", False, False),
])
async def test_el_suscriptor_solo_encola_los_canales_de_whatsapp(monkeypatch, channel, enabled, queued):
    from app.core.events import DealPostPublished
    from app.modules.whatsapp.application import subscriber

    queue = AsyncMock(return_value=True)
    monkeypatch.setattr(subscriber, "queue_whatsapp_post", queue)
    monkeypatch.setattr(subscriber, "get_settings", lambda: _settings(whatsapp_enabled=enabled))

    await subscriber.on_deal_post_published(DealPostPublished(
        session="S", channel_id=channel, text=POST, deal_id="d1", card=b"C", image_url="u", whatsapp_text="editado",
    ))

    assert queue.await_count == (1 if queued else 0)
    if queued:
        args, kwargs = queue.await_args
        assert args[0] == "S" and kwargs["whatsapp_text"] == "editado" and kwargs["card"] == b"C"


# ── Cliente de la pasarela ───────────────────────────────────────────────────

def _response(status=200, body=None):
    response = MagicMock(status_code=status)
    response.json.return_value = body if body is not None else {}
    return response


def test_cliente_manda_el_token_en_cabecera_y_la_imagen_en_base64():
    http = MagicMock()
    http.post.return_value = _response(body={"ok": True, "id": "MSG1"})
    client = WhatsAppGatewayClient("http://gw:3000/", "secreto", http=http)

    assert client.send(JID, "hola", b"IMG", (1200, 800)) == "MSG1"

    url = http.post.call_args.args[0]
    kwargs = http.post.call_args.kwargs
    assert url == "http://gw:3000/send" and "secreto" not in url
    assert kwargs["headers"] == {"Authorization": "Bearer secreto"}
    assert kwargs["json"] == {"jid": JID, "text": "hola", "image_base64": "SU1H", "width": 1200, "height": 800}


@pytest.mark.parametrize("exc, unknown, offline", [
    (requests.ReadTimeout(), True, False),
    (requests.ConnectTimeout(), False, True),
    # Solo se repite si consta que no llegó a conectar.
    (requests.ConnectionError(MaxRetryError(None, "/send", NewConnectionError(None, "rechazada"))), False, True),
    (requests.ConnectionError(ProtocolError("Connection aborted.", ConnectionResetError())), True, False),
    (requests.ConnectionError(), True, False),
    (requests.exceptions.ChunkedEncodingError(), True, False),
    (requests.exceptions.InvalidURL(), False, True),
])
def test_cliente_distingue_caida_de_resultado_desconocido(exc, unknown, offline):
    http = MagicMock()
    http.post.side_effect = exc
    with pytest.raises(GatewayError) as err:
        WhatsAppGatewayClient("http://gw", "secreto", http=http).send(JID, "hola")
    assert err.value.unknown is unknown and err.value.offline is offline
    assert "secreto" not in str(err.value)


@pytest.mark.parametrize("answer, sent", [
    (b"", None),  # la recibe y se cae sin contestar
    (b"HTTP/1.1 200 OK\r\nContent-Length: 50\r\n\r\n{", None),  # se corta a media respuesta
    (b"HTTP/1.1 200 OK\r\nContent-Length: 4\r\n\r\nhola", True),  # publicada, pero la respuesta no se entiende
])
def test_cliente_con_un_corte_de_verdad_despues_de_recibirla(answer, sent):
    with socket.create_server(("127.0.0.1", 0)) as server:
        def serve():
            connection, _ = server.accept()
            with connection:
                received = b""
                while b'"text"' not in received:
                    received += connection.recv(65536)
                connection.sendall(answer)

        thread = threading.Thread(target=serve, daemon=True)
        thread.start()
        client = WhatsAppGatewayClient(f"http://127.0.0.1:{server.getsockname()[1]}", "t")
        if sent:
            assert client.send(JID, "hola") is None
        else:
            with pytest.raises(GatewayError) as err:
                client.send(JID, "hola")
            assert err.value.unknown and not err.value.offline
        thread.join(5)


def test_cliente_sin_nadie_escuchando_se_puede_repetir():
    with socket.create_server(("127.0.0.1", 0)) as server:
        port = server.getsockname()[1]
    with pytest.raises(GatewayError) as err:
        WhatsAppGatewayClient(f"http://127.0.0.1:{port}", "t").send(JID, "hola")
    assert err.value.offline and not err.value.unknown


def test_cliente_503_es_sin_conexion_y_500_o_400_son_intentos():
    http = MagicMock()
    http.post.return_value = _response(503, {"error": "WhatsApp no está conectado"})
    with pytest.raises(GatewayError) as err:
        WhatsAppGatewayClient("http://gw", "t", http=http).send(JID, "x")
    assert err.value.offline and "no está conectado" in str(err.value)
    http.post.return_value = _response(500, {"error": "subida rechazada"})
    with pytest.raises(GatewayError) as err:
        WhatsAppGatewayClient("http://gw", "t", http=http).send(JID, "x")
    assert not err.value.offline and err.value.status == 500
    http.post.return_value = _response(400, {"error": "falta text"})
    with pytest.raises(GatewayError) as err:
        WhatsAppGatewayClient("http://gw", "t", http=http).send(JID, "x")
    assert not err.value.offline and err.value.status == 400


# ── Job de publicación ───────────────────────────────────────────────────────

class _Repo:
    def __init__(self, posts=(), last=None, today=0, expired_deals=()):
        self.posts = list(posts)
        self.last = last
        self.today = today
        self.expired_deals = set(expired_deals)

    async def last_published_at(self):
        return self.last

    async def published_since(self, since):
        return self.today

    async def next_due(self, now):
        due = [
            p for p in self.posts
            if p.status == "pending" and p.deal_id not in self.expired_deals
            and (p.not_before is None or p.not_before <= now)
        ]
        return max(due, key=lambda p: p.created_at) if due else None

    async def discard_expired(self, now, reason):
        """Como el UPDATE ... RETURNING: solo devuelve las que pasa de pendiente a error."""
        discarded = []
        for p in self.posts:
            if p.status == "pending" and p.deal_id in self.expired_deals:
                p.status, p.image, p.last_error = "error", None, p.last_error or reason
                discarded.append((p.id, p.text))
        return discarded

    async def discard_older(self, before, reason):
        old = [p for p in self.posts if p.status == "pending" and p.sending_at is None and p.created_at < before]
        for p in old:
            p.status, p.image, p.last_error = "error", None, p.last_error or reason
        return [p.id for p in old]


class _Session:
    def __init__(self):
        self.commit = AsyncMock()
        self.rollback = AsyncMock()


class _Client:
    def __init__(self, connection="open", role="OWNER", fail=None, pairing=None):
        self.connection = connection
        self.role = role
        self.fail = list(fail or [])
        self.pairing = pairing
        self.sent = []
        self.channel_calls = []

    def status(self):
        return GatewayStatus(connection=self.connection, pairing_code=self.pairing)

    def channel(self, *, jid=None, invite=None):
        self.channel_calls.append(jid or invite)
        return {"jid": JID, "name": "BuenCholloTech", "role": self.role}

    def send(self, jid, text, image=None, size=None):
        self.sent.append((jid, text, image, size))
        if self.fail:
            raise self.fail.pop(0)
        return "MSG1"


def _post(**kw):
    base = dict(
        id="p1", text="🔥 *Webcam*\n\nresto", image=_jpeg((1200, 800)), status="pending", attempts=0,
        created_at=NOW - timedelta(minutes=5), not_before=NOW - timedelta(minutes=3),
    )
    return WhatsAppPost(**{**base, **kw})


def _publisher(repo, client, settings=None):
    notices = []
    publisher = pub.WhatsAppPublisher(_Session(), repo, settings or _settings(), client=client, notify=notices.append)
    return publisher, notices


@pytest.mark.asyncio
async def test_publica_con_imagen_y_su_tamano():
    post = _post()
    client = _Client()
    publisher, notices = _publisher(_Repo([post]), client)

    assert await publisher.run(NOW) == 1

    jid, text, image, size = client.sent[0]
    assert jid == JID and text.startswith("🔥 *Webcam*") and image is not None and size == (1200, 800)
    assert post.status == "published" and post.message_id == "MSG1" and post.published_at == NOW
    assert post.image is None and notices == []


@pytest.mark.asyncio
async def test_el_intervalo_se_cuenta_en_minutos_enteros():
    # Publicada a las HH:00:08; el paso de las HH:20:00 ya puede publicar.
    start = NOW.replace(second=0, microsecond=0)
    client = _Client()
    publisher, _ = _publisher(_Repo([_post()], last=start + timedelta(seconds=8)), client)
    assert await publisher.run(start + timedelta(minutes=19)) == 0
    assert await publisher.run(start + timedelta(minutes=20)) == 1


@pytest.mark.asyncio
async def test_respeta_el_intervalo_minimo_y_el_tope_diario():
    client = _Client()
    publisher, _ = _publisher(_Repo([_post()], last=NOW - timedelta(minutes=10)), client)
    assert await publisher.run(NOW) == 0

    publisher, _ = _publisher(_Repo([_post()], last=NOW - timedelta(minutes=25), today=15), client)
    assert await publisher.run(NOW) == 0

    publisher, _ = _publisher(_Repo([_post()], last=NOW - timedelta(minutes=25), today=14), client)
    assert await publisher.run(NOW) == 1
    assert len(client.sent) == 1


@pytest.mark.asyncio
async def test_una_sola_publicacion_por_paso():
    posts = [_post(id="p1", created_at=NOW - timedelta(minutes=6)), _post(id="p2")]
    client = _Client()
    publisher, _ = _publisher(_Repo(posts), client)
    assert await publisher.run(NOW) == 1
    assert [p.status for p in posts] == ["pending", "published"]


@pytest.mark.asyncio
async def test_con_cola_acumulada_sale_primero_la_mas_reciente():
    posts = [
        _post(id="vieja", text="vieja", created_at=NOW - timedelta(hours=5)),
        _post(id="nueva", text="nueva", created_at=NOW - timedelta(minutes=5)),
        _post(id="media", text="media", created_at=NOW - timedelta(hours=2)),
    ]
    client = _Client()
    repo = _Repo(posts)
    sent = []
    for minutes in (0, 20, 40):
        publisher, _ = _publisher(repo, client)
        assert await publisher.run(NOW + timedelta(minutes=minutes)) == 1
        sent.append(client.sent[-1][1])
    assert sent == ["nueva", "media", "vieja"]


@pytest.mark.asyncio
async def test_sin_cola_no_pregunta_a_la_pasarela():
    client = MagicMock()
    publisher, _ = _publisher(_Repo([]), client)
    assert await publisher.run(NOW) == 0
    client.status.assert_not_called()


@pytest.mark.asyncio
async def test_desvinculado_no_gasta_intentos_y_avisa_como_mucho_cada_6_horas():
    post = _post()
    client = _Client(connection="pairing", pairing="ABCD-EFGH")
    publisher, notices = _publisher(_Repo([post]), client)

    await publisher.run(NOW)
    await publisher.run(NOW + timedelta(minutes=1))
    assert post.status == "pending" and post.attempts == 0 and client.sent == []
    assert len(notices) == 1 and "ABCD-EFGH" in notices[0]

    await publisher.run(NOW + timedelta(hours=6, minutes=1))
    assert len(notices) == 2


@pytest.mark.asyncio
async def test_un_corte_que_se_recupera_solo_no_avisa():
    client = _Client(connection="connecting")
    repo = _Repo([_post()])
    seen = []
    for minutes, connection in enumerate(("connecting", "open", "connecting", "connecting")):
        client.connection = connection
        publisher, notices = _publisher(repo, client)  # uno nuevo en cada paso, como el job
        await publisher.run(NOW + timedelta(minutes=5 * minutes))
        seen.append(len(notices))
        if connection == "open":
            assert repo.posts[0].status == "published"
            repo.posts.append(_post(id="p2"))
    assert seen == [0, 0, 0, 1]
    assert repo.posts[1].status == "pending" and repo.posts[1].attempts == 0


@pytest.mark.asyncio
async def test_pasarela_caida_al_enviar_no_gasta_intentos():
    post = _post()
    client = _Client(fail=[GatewayError("no responde", offline=True)])
    publisher, notices = _publisher(_Repo([post]), client)
    assert await publisher.run(NOW) == 0
    assert post.attempts == 0 and post.status == "pending" and len(notices) == 1


@pytest.mark.asyncio
async def test_tras_dos_fallos_con_imagen_sale_solo_el_texto():
    post = _post()
    client = _Client(fail=[GatewayError("subida rechazada", status=500), GatewayError("subida rechazada", status=500)])
    publisher, _ = _publisher(_Repo([post]), client)

    await publisher.run(NOW)
    await publisher.run(NOW + timedelta(minutes=1))
    assert post.attempts == 2 and post.status == "pending"
    await publisher.run(NOW + timedelta(minutes=2))

    assert [s[2] is not None for s in client.sent] == [True, True, False]
    assert post.status == "published" and "solo con texto" in post.last_error


@pytest.mark.asyncio
async def test_al_quinto_fallo_se_descarta_y_avisa():
    post = _post(attempts=4, image=None)
    client = _Client(fail=[GatewayError("HTTP 400 falta text", status=400)])
    publisher, notices = _publisher(_Repo([post]), client)
    await publisher.run(NOW)
    assert post.status == "error" and len(notices) == 1 and "Webcam" in notices[0]


@pytest.mark.asyncio
async def test_sin_confirmacion_se_da_por_publicada_y_no_se_repite():
    post = _post()
    client = _Client(fail=[GatewayError("tiempo agotado", unknown=True)])
    publisher, notices = _publisher(_Repo([post]), client)
    assert await publisher.run(NOW) == 1
    assert post.status == "published" and "revisa el Canal" in notices[0]


@pytest.mark.asyncio
async def test_no_publica_un_chollo_caducado_y_avisa():
    post = _post(deal_id="d-caducado")
    client = _Client()
    publisher, notices = _publisher(_Repo([post], expired_deals={"d-caducado"}), client)
    assert await publisher.run(NOW) == 0
    assert post.status == "error" and post.image is None and client.sent == [] and len(notices) == 1
    assert post.last_error == pub.EXPIRED


@pytest.mark.asyncio
@pytest.mark.parametrize("deal_id", ["d-vigente", None])
@pytest.mark.parametrize("age, sent", [(timedelta(hours=24), 1), (timedelta(hours=24, minutes=1), 0)])
async def test_lo_que_lleva_mas_de_24_horas_se_descarta_sin_avisar_a_admin(deal_id, age, sent, caplog):
    """Como en Instagram y Facebook, pero solo queda en el estado de la cola y en el registro."""
    post = _post(deal_id=deal_id, created_at=NOW - age)
    client = _Client()
    publisher, notices = _publisher(_Repo([post]), client)
    assert await publisher.run(NOW) == len(client.sent) == sent
    assert notices == []
    if not sent:
        assert (post.status, post.image, post.last_error) == ("error", None, pub.TOO_OLD)
        assert "p1" in caplog.text and pub.TOO_OLD in caplog.text


@pytest.mark.asyncio
async def test_las_caducadas_se_descartan_juntas_y_sale_una_vigente():
    old = [_post(id=f"old{i}", deal_id=f"d{i}", text=f"🔥 *Vieja {i}*") for i in range(3)]
    fresh = _post(id="fresh", deal_id="ok", text="🔥 *Nueva*", created_at=NOW - timedelta(minutes=30))
    client = _Client()
    session = _Session()
    notices = []
    repo = _Repo([*old, fresh], expired_deals={"d0", "d1", "d2"})
    publisher = pub.WhatsAppPublisher(session, repo, _settings(), client=client, notify=notices.append)

    assert await publisher.run(NOW) == 1

    assert [p.status for p in old] == ["error"] * 3 and fresh.status == "published"
    assert [text for _, text, _, _ in client.sent] == ["🔥 *Nueva*"]
    assert len(notices) == 1 and all(f"Vieja {i}" in notices[0] for i in range(3))


@pytest.mark.asyncio
async def test_el_descarte_se_guarda_antes_de_avisar_y_aunque_se_haya_llegado_al_tope():
    post = _post(deal_id="d-caducado")
    session = _Session()
    order = []
    session.commit = AsyncMock(side_effect=lambda: order.append("commit"))
    publisher = pub.WhatsAppPublisher(
        session, _Repo([post], today=15, expired_deals={"d-caducado"}), _settings(), client=_Client(),
        notify=lambda text: order.append("aviso"),
    )
    assert await publisher.run(NOW) == 0
    assert post.status == "error" and order == ["commit", "aviso"]


@pytest.mark.asyncio
async def test_dos_ejecuciones_concurrentes_descartan_y_avisan_una_sola_vez():
    post = _post(deal_id="d-caducado")
    repo = _Repo([post], today=15, expired_deals={"d-caducado"})
    notices = []
    publishers = [
        pub.WhatsAppPublisher(_Session(), repo, _settings(), client=_Client(), notify=notices.append) for _ in range(2)
    ]
    await asyncio.gather(*(p.run(NOW) for p in publishers))
    assert post.status == "error" and len(notices) == 1


@pytest.mark.asyncio
async def test_si_falla_el_commit_del_descarte_no_avisa():
    post = _post(deal_id="d-caducado")
    session = _Session()
    session.commit = AsyncMock(side_effect=RuntimeError("bd caída"))
    notices = []
    publisher = pub.WhatsAppPublisher(
        session, _Repo([post], expired_deals={"d-caducado"}), _settings(), client=_Client(), notify=notices.append
    )
    with pytest.raises(RuntimeError):
        await publisher.run(NOW)
    assert notices == []


@pytest.mark.asyncio
async def test_resuelve_el_enlace_de_invitacion_una_vez():
    settings = _settings(whatsapp_channel="https://whatsapp.com/channel/0029VbD7ZIt4dTnQlrLmfs0Y")
    client = _Client()
    posts = [_post(id="p1"), _post(id="p2")]
    publisher, _ = _publisher(_Repo(posts), client, settings)
    await publisher.run(NOW)
    publisher, _ = _publisher(_Repo(posts), client, settings)
    await publisher.run(NOW + timedelta(minutes=30))
    assert client.channel_calls == ["0029VbD7ZIt4dTnQlrLmfs0Y"]
    assert [s[0] for s in client.sent] == [JID, JID]


@pytest.mark.asyncio
async def test_si_la_cuenta_no_administra_el_canal_no_publica_y_avisa():
    post = _post()
    client = _Client(role="SUBSCRIBER")
    publisher, notices = _publisher(_Repo([post]), client)
    assert await publisher.run(NOW) == 0
    assert client.sent == [] and post.attempts == 0 and "no administra" in notices[0]


@pytest.mark.asyncio
async def test_apagado_no_hace_nada():
    client = MagicMock()
    publisher, _ = _publisher(_Repo([_post()]), client, _settings(whatsapp_enabled=False))
    assert await publisher.run(NOW) == 0
    client.status.assert_not_called()


def test_el_dia_empieza_a_medianoche_de_madrid():
    assert pub.start_of_day(NOW) == datetime(2026, 11, 25, 23, 0, tzinfo=timezone.utc)


# ── Estado (admin) ───────────────────────────────────────────────────────────

def test_el_estado_exige_admin():
    from app.main import app

    response = TestClient(app).get("/v1/whatsapp/status")
    assert response.status_code in {401, 403}


# ── Resumen semanal y otras publicaciones (WhatsAppPostRequested) ────────────

@pytest.mark.asyncio
async def test_el_resumen_semanal_se_encola_con_su_collage_y_sin_quitar_precios(monkeypatch):
    from contextlib import asynccontextmanager

    from app.core.events import WhatsAppPostRequested
    from app.modules.whatsapp.application import subscriber

    session = MagicMock()
    session.commit = AsyncMock()

    @asynccontextmanager
    async def fake_job_session(settings):
        yield session

    queue = AsyncMock(return_value=True)
    monkeypatch.setattr(subscriber, "queue_whatsapp_post", queue)
    monkeypatch.setattr(subscriber, "job_session", fake_job_session)
    monkeypatch.setattr(subscriber, "get_settings", lambda: _settings(database_url="postgresql+asyncpg://x/y"))

    await subscriber.on_whatsapp_post_requested(
        WhatsAppPostRequested(telegram_text="TOP", whatsapp_text="*TOP*", image=b"COLLAGE")
    )

    kwargs = queue.await_args.kwargs
    assert kwargs["card"] == b"COLLAGE" and kwargs["whatsapp_text"] == "*TOP*" and kwargs["strip_prices"] is False
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_strip_prices_false_conserva_los_precios_aunque_haya_imagen():
    session = _queue_session()
    await queue_whatsapp_post(
        session, _settings(), deal_id=None, telegram_text=POST, whatsapp_text=_wa(POST), card=b"COLLAGE",
        image_url=None, strip_prices=False, now=NOW,
    )
    assert "29,99" in session.add.call_args.args[0].text


@pytest.mark.asyncio
async def test_resumen_semanal_avisa_a_whatsapp_solo_si_esta_activo(monkeypatch):
    from app.core import events
    from app.modules.telegram.application.weekly_digest import announce_to_whatsapp

    seen = []

    async def fake_publish(event):
        seen.append(event)

    monkeypatch.setattr(events, "publish", fake_publish)
    service = MagicMock(last_image=b"IMG")
    digest = MagicMock(telegram_text="pie", full_text="completo", whatsapp_text="*wa*")

    await announce_to_whatsapp(service, digest, _settings(whatsapp_enabled=False))
    await announce_to_whatsapp(service, digest, _settings(whatsapp_channels="main"))
    assert seen == []
    await announce_to_whatsapp(service, digest, _settings())
    assert seen[0].telegram_text == "completo" and seen[0].image == b"IMG" and seen[0].whatsapp_text == "*wa*"


# ── Sin copia «versión WhatsApp» al canal Admin con el Canal automático ──────

@pytest.mark.asyncio
async def test_programadas_sin_copia_al_admin(monkeypatch):
    from app.modules.scheduled_deals.application import publication_worker as pw

    copy = MagicMock()
    monkeypatch.setattr(pw, "send_whatsapp_copy", copy)
    worker = pw.ScheduledPublicationWorker(
        None, None, None, MagicMock(), "-100main", "-100admin", whatsapp_auto=lambda c: c == "-100admin"
    )
    await worker._send_whatsapp_copy(MagicMock(telegram_text="t", image_url=None), "-100admin")
    copy.assert_not_called()

    # Un canal que no publica en WhatsApp conserva la copia manual.
    await worker._send_whatsapp_copy(MagicMock(telegram_text="t", image_url=None), "-100otro")
    copy.assert_called_once()


def test_resumen_semanal_sin_copia_al_admin(monkeypatch):
    from app.modules.telegram.application import weekly_digest as wd

    copy = MagicMock()
    monkeypatch.setattr(wd, "send_whatsapp_copy", copy)
    bot = MagicMock()
    bot.send_photo_bytes.return_value = True
    service = wd.WeeklyDigestService(MagicMock(), bot, lambda t: [], "-100admin", "https://x", whatsapp_copy=False)
    monkeypatch.setattr(service, "collage", lambda digest: b"IMG")
    digest = MagicMock(telegram_text="pie", caption_fits=True)

    assert service.send(digest) is True
    copy.assert_not_called()
    assert service.last_image == b"IMG"


def test_el_resumen_semanal_apaga_la_copia_con_whatsapp_activo():
    from app.modules.telegram.application.weekly_digest import build_weekly_digest_service

    session = MagicMock()
    assert build_weekly_digest_service(session, _settings()).whatsapp_copy is False
    # Con solo `main`, el resumen (que sale en el Admin) no va a WhatsApp: se conserva la copia.
    assert build_weekly_digest_service(session, _settings(whatsapp_channels="main")).whatsapp_copy is True



# ── Revisión de código (2026-11-26) ─────────────────────────────────────────

def test_que_canales_publican_en_whatsapp():
    from app.core.channels import whatsapp_publishes

    assert whatsapp_publishes("-100admin", _settings())
    assert not whatsapp_publishes("-100admin", _settings(whatsapp_channels="main"))
    assert not whatsapp_publishes("-100main", _settings(whatsapp_enabled=False))
    assert not whatsapp_publishes("-100otro", _settings())


@pytest.mark.asyncio
async def test_sin_chollo_no_repite_el_mismo_texto():
    session = _queue_session(existing=True)
    ok = await queue_whatsapp_post(session, _settings(), deal_id=None, telegram_text="TOP", card=None, image_url=None)
    assert ok is False and not session.add.called


@pytest.mark.asyncio
async def test_la_comprobacion_de_duplicados_va_dentro_del_savepoint():
    """Si la consulta falla (tabla sin migrar), el savepoint la aísla: no se
    aborta la transacción de Telegram que prestó la sesión."""
    order = []
    session = _queue_session()

    class _Tracking(_Nested):
        async def __aenter__(self):
            order.append("savepoint")
            return self

    session.begin_nested.return_value = _Tracking()

    async def execute(*args, **kwargs):
        order.append("select")
        raise RuntimeError("relation whatsapp_posts does not exist")

    session.execute = execute
    assert await queue_whatsapp_post(session, _settings(), deal_id="d1", telegram_text=POST, card=b"C", image_url=None) is False
    assert order == ["savepoint", "select"]


def test_cliente_504_es_resultado_desconocido_y_401_configuracion():
    http = MagicMock()
    http.post.return_value = _response(504, {"error": "WhatsApp no confirmó"})
    with pytest.raises(GatewayError) as err:
        WhatsAppGatewayClient("http://gw", "t", http=http).send(JID, "x")
    assert err.value.unknown and not err.value.offline
    http.post.return_value = _response(401, {"error": "no autorizado"})
    with pytest.raises(GatewayError) as err:
        WhatsAppGatewayClient("http://gw", "t", http=http).send(JID, "x")
    assert err.value.config and not err.value.unknown


@pytest.mark.asyncio
async def test_token_mal_configurado_no_gasta_intentos_y_avisa_una_vez():
    posts = [_post(id="p1"), _post(id="p2")]
    client = _Client(fail=[GatewayError("HTTP 401", status=401), GatewayError("HTTP 401", status=401)])
    publisher, notices = _publisher(_Repo(posts), client)
    await publisher.run(NOW)
    await publisher.run(NOW + timedelta(minutes=1))
    assert [p.attempts for p in posts] == [0, 0] and [p.status for p in posts] == ["pending", "pending"]
    assert len(notices) == 1 and "WHATSAPP_GATEWAY_TOKEN" in notices[0]


@pytest.mark.asyncio
async def test_canal_inexistente_avisa_sin_gastar_intentos():
    post = _post()
    client = _Client()
    client.channel = MagicMock(side_effect=GatewayError("HTTP 404 Canal no encontrado", status=404))
    publisher, notices = _publisher(_Repo([post]), client)
    assert await publisher.run(NOW) == 0
    assert post.attempts == 0 and "no se encuentra el Canal" in notices[0]


@pytest.mark.asyncio
async def test_el_rol_se_vuelve_a_comprobar_cada_6_horas():
    client = _Client()
    posts = [_post(id=f"p{i}") for i in range(3)]
    for i, moment in enumerate([NOW, NOW + timedelta(hours=1), NOW + timedelta(hours=7)]):
        publisher, _ = _publisher(_Repo(posts[i:]), client)
        await publisher.run(moment)
    assert len(client.channel_calls) == 2
