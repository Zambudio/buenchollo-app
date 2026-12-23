import asyncio
import base64
import http.client
import json
import socket
import threading
import time

import pytest
from telethon.tl.functions import messages

from mensajero import relevo, servidor
from mensajero.registro import Ledger
from mensajero.relevo import Relay
from mensajero.terminal import UserError
from tests.servicio import ENTITIES, MAIN, PHOTO, FakeAccount

TOKEN = "t" * 32


@pytest.fixture
def telegram():
    return FakeAccount()


@pytest.fixture
def ask(tmp_path, telegram):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    ledger, started, box = Ledger(tmp_path / "registro.db"), threading.Event(), {}

    async def main():
        box["loop"], box["stop"] = asyncio.get_running_loop(), asyncio.Event()
        asyncio.get_running_loop().call_later(0.1, started.set)
        await servidor.serve(Relay(ledger, lambda: telegram), TOKEN, port, box["stop"])

    thread = threading.Thread(target=lambda: asyncio.run(main()))
    thread.start()
    started.wait(5)

    def request(method, path, body=None, token=TOKEN):
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        raw = body if isinstance(body, bytes) else json.dumps(body).encode() if body is not None else None
        connection.request(method, path, raw, {"Authorization": f"Bearer {token}"} if token else {})
        response = connection.getresponse()
        return response.status, json.loads(response.read())

    yield request
    box["loop"].call_soon_threadsafe(box["stop"].set)
    thread.join(10)
    ledger.close()


def body(**changes):
    return {
        "clave": "p-1", "canal": MAIN, "texto": "🍄 texto", "entidades": ENTITIES,
        "foto": base64.b64encode(PHOTO).decode(), "caduca": time.time() + 25, **changes,
    }


def test_publishes_and_repeats_the_same_answer(ask, telegram):
    status, first = ask("POST", "/relays", body())
    assert status == 200 and first["estado"] == "enviado" and first["message_id"] == 900 and first["base"]
    assert ask("POST", "/relays", body()) == (200, first)
    assert ask("POST", "/relays/p-1/cancel")[1] == first
    assert len(telegram.writes) == 1


def test_asking_for_a_doubtful_one_looks_in_the_channel(ask, telegram, monkeypatch):
    monkeypatch.setattr(relevo, "SETTLE_SECONDS", 0)
    telegram.lose.add(messages.SendMediaRequest)
    telegram.hide = True
    assert ask("POST", "/relays", body())[1]["estado"] == "dudoso"
    telegram.hide = False
    answer = ask("GET", "/relays/p-1")[1]
    assert (answer["estado"], answer["message_id"]) == ("enviado", 900)
    assert len(telegram.writes) == 1 and ask("GET", "/relays/otra")[0] == 404


def test_a_request_after_its_cancel_does_not_send(ask, telegram):
    assert ask("POST", "/relays/p-1/cancel")[1]["estado"] == "anulado"
    assert ask("POST", "/relays", body())[1]["estado"] == "anulado"
    assert telegram.writes == []


def test_health_needs_the_token_and_ping_says_nothing(ask):
    assert ask("GET", "/ping", token=None) == (200, {"ok": True})
    for token in (None, "", "x" * 32):
        assert ask("GET", "/health", token=token)[0] == 401
        assert ask("POST", "/relays/p-1/cancel", token=token)[0] == 401
    status, health = ask("GET", "/health")
    assert status == 200 and set(health) == {"lista", "motivo", "avisar", "titular", "base"}


@pytest.mark.parametrize("raw", [
    b"{", b"[]", b"{}", body(clave=""), body(clave="x" * 200), body(texto=" "), body(foto="%%"), body(caduca="x"),
    body(entidades="x"),
])
def test_bad_requests_do_nothing(ask, telegram, raw):
    assert ask("POST", "/relays", raw)[0] == 400
    assert telegram.writes == []


def test_unknown_routes(ask):
    assert ask("GET", "/x")[0] == 404 and ask("POST", "/x")[0] == 404
    assert ask("POST", "/session/notified") == (200, {"ok": True})


def test_without_a_token_nobody_gets_in():
    class Closed(servidor.Handler):
        def __init__(self):
            self.headers, self.token, self.answers = {"Authorization": "Bearer "}, "", []

        def _answer(self, status, data):
            self.answers.append(status)

    handler = Closed()
    assert not handler._authorized() and handler.answers == [401]


def test_one_process_per_session(tmp_path):
    lock = servidor.lock_account(tmp_path)
    with pytest.raises(UserError):
        servidor.lock_account(tmp_path)
    lock.close()
    servidor.lock_account(tmp_path).close()


def test_never_creates_a_session(tmp_path):
    assert servidor.make_client(tmp_path) is None
    (tmp_path / "claves.json").write_text('{"api_id": 1, "api_hash": "x"}', encoding="utf-8")
    assert servidor.make_client(tmp_path) is None
    assert not (tmp_path / "mensajero.session").exists()
