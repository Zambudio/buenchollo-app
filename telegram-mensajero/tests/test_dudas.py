"""Un envío dudoso se busca en el canal principal y nunca se vuelve a enviar."""

import asyncio
from datetime import datetime, timezone

import pytest
from telethon import errors
from telethon.tl import types
from telethon.tl.functions import messages

from mensajero.canal import MainChannel
from mensajero.registro import DOUBTFUL, REJECTED, SENT, Entry, Ledger
from mensajero.relevo import Order, Relay
from tests.fakes import ADMIN_ID, MAIN_ID, main_channel, post
from tests.servicio import ENTITIES, MAIN, PHOTO, Clock, FakeAccount

SEND = messages.SendMediaRequest
READ = messages.GetHistoryRequest


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def path(tmp_path):
    return tmp_path / "registro.db"


@pytest.fixture
def telegram(clock):
    return FakeAccount(clock=clock)


@pytest.fixture
def relay(path, clock, telegram):
    relay = start(path, clock, telegram)
    yield relay
    relay.ledger.close()


def start(path, clock, telegram):
    return Relay(Ledger(path, now=clock), lambda: telegram, now=clock, sleep=clock.sleep)


def order(clock, key="a", **changes):
    return Order(**{
        "key": key, "channel": MAIN, "text": "🍄 texto", "entities": ENTITIES, "photo": PHOTO, "expires": clock() + 25,
        **changes,
    })


def run(coroutine):
    return asyncio.run(coroutine)


def test_a_lost_answer_is_found_in_the_channel(relay, clock, telegram):
    telegram.lose.add(SEND)
    assert run(relay.send(order(clock))) == Entry(SENT, 900)
    assert len(telegram.writes) == 1
    assert [r.peer.channel_id for r in telegram.of(READ)] == [MAIN_ID]


def test_what_is_not_seen_is_never_sent_again(relay, clock, telegram):
    telegram.fail[SEND] = ConnectionError()
    assert run(relay.send(order(clock))).state == DOUBTFUL
    telegram.fail.clear()
    for _ in range(3):
        clock.now += 300
        assert run(relay.status("a")).state == DOUBTFUL
    run(relay.send(order(clock)))
    assert len(telegram.writes) == 1 and telegram.sent == {}


@pytest.mark.parametrize("hidden", ["sin verse", "sin poder leer"])
def test_it_is_found_as_soon_as_it_can_be_seen(relay, clock, telegram, hidden):
    telegram.lose.add(SEND)
    telegram.hide = hidden == "sin verse"
    if not telegram.hide:
        telegram.fail[READ] = ConnectionError()
    assert run(relay.send(order(clock))).state == DOUBTFUL
    telegram.hide = False
    telegram.fail.clear()
    assert run(relay.status("a")) == Entry(SENT, 900)
    assert len(telegram.writes) == 1


def test_an_identical_older_post_is_not_mistaken_for_it(relay, clock, telegram):
    assert run(relay.send(order(clock, "antes"))).message_id == 900
    telegram.fail[SEND] = ConnectionError()
    assert run(relay.send(order(clock))).state == DOUBTFUL


@pytest.mark.parametrize("arrived", [True, False])
def test_a_restart_while_sending_only_looks_for_it(path, clock, telegram, arrived):
    telegram.lose.add(SEND)
    telegram.fail[READ] = ConnectionError()
    if not arrived:
        telegram.fail[SEND] = ConnectionError()
    relay = start(path, clock, telegram)
    run(relay.send(order(clock)))
    relay.ledger._db.execute("UPDATE envios SET estado = 'reservado'")  # el corte llegó antes que la respuesta
    relay.ledger.close()
    telegram.fail.clear()
    again = start(path, clock, telegram)
    assert run(again.status("a")).state == (SENT if arrived else DOUBTFUL)
    assert len(telegram.writes) == 1
    again.ledger.close()


def test_a_restart_before_sending_is_a_sure_no(path, clock, telegram):
    ledger = Ledger(path, now=clock)
    ledger.accept("a", "texto")
    ledger.close()
    again = start(path, clock, telegram)
    assert run(again.status("a")).state == REJECTED and telegram.calls == []
    again.ledger.close()


def test_asking_does_not_disturb_what_is_known_nor_a_pause(relay, clock, telegram):
    assert run(relay.status("nunca")) is None
    telegram.fail[SEND] = ConnectionError()
    telegram.fail[READ] = errors.FloodWaitError(None, 300)
    run(relay.send(order(clock)))
    calls = len(telegram.calls)
    assert run(relay.status("a")).state == DOUBTFUL and len(telegram.calls) == calls


def test_the_text_is_kept_only_while_in_doubt(relay, clock, telegram):
    telegram.lose.add(SEND)
    run(relay.send(order(clock)))
    assert relay.ledger._db.execute("SELECT count(*) FROM envios WHERE texto IS NOT NULL").fetchone()[0] == 0


# ── Leer el canal ─────────────────────────────────────────────────────────────


def at(message_id, second, text="uno dos", **changes):
    when = datetime.fromtimestamp(second, timezone.utc)
    return post(message_id, **{"peer_id": types.PeerChannel(MAIN_ID), "date": when, "message": text, **changes})


def find(history, text="uno  dos ", since=100.0, known=()):
    telegram = FakeAccount(main_channel())
    telegram.history = history
    door = MainChannel(telegram)

    async def scenario():
        await door.check()
        return await door.find(text, since, known)

    return run(scenario())


def test_find_compares_text_date_channel_and_known_messages():
    old = at(1, 50)
    assert find([at(3, 120), old]) == 3
    assert find([at(3, 120), at(2, 110), old], known={3}) == 2
    assert find([at(3, 120, "otro"), old]) is None
    assert find([old]) is None
    assert find([at(3, 120, peer_id=types.PeerChannel(ADMIN_ID)), old]) is None
