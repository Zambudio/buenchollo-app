import asyncio
import logging
import sqlite3

import pytest
from telethon import errors
from telethon.tl.functions import channels, messages, upload, users

from mensajero import relevo
from mensajero.registro import CANCELLED, DOUBTFUL, REJECTED, RESERVED, SENT, Ledger
from mensajero.relevo import Order, Relay
from tests.fakes import OWNER_ID, OWNER_NAME
from tests.servicio import ENTITIES, MAIN, PHOTO, Clock, FakeAccount

SEND = messages.SendMediaRequest


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def ledger(tmp_path, clock):
    ledger = Ledger(tmp_path / "registro.db", now=clock)
    yield ledger
    ledger.close()


@pytest.fixture
def telegram(clock):
    return FakeAccount(clock=clock)


@pytest.fixture
def relay(ledger, clock, telegram):
    return Relay(ledger, lambda: telegram, now=clock, sleep=clock.sleep)


def order(clock, key="a", **changes):
    fields = {
        "key": key, "channel": MAIN, "text": "🍄 texto", "entities": ENTITIES, "photo": PHOTO, "expires": clock() + 25,
    }
    return Order(**{**fields, **changes})


def run(coroutine):
    return asyncio.run(coroutine)


def test_sends_once_per_key(relay, clock, telegram):
    async def twice():
        return await asyncio.gather(relay.send(order(clock)), relay.send(order(clock)))

    first, second = run(twice())
    assert first == second and first.state == SENT and first.message_id == 900
    assert len(telegram.writes) == 1


def test_waits_between_posts_and_expires_if_it_takes_too_long(relay, clock, telegram):
    run(relay.send(order(clock)))
    assert run(relay.send(order(clock, "b"))).state == SENT
    assert clock.slept[-1] == relevo.MIN_GAP_SECONDS
    late = run(relay.send(order(clock, "c", expires=clock() + 5)))
    assert (late.state, late.reason) == (REJECTED, "caducado")
    assert len(telegram.writes) == 2


def test_cancelled_while_preparing_is_never_sent(relay, clock, telegram):
    async def scenario():
        async def cancel_then_wait(seconds):
            assert relay.cancel("a").state == CANCELLED

        relay._sleep = cancel_then_wait
        return await relay.send(order(clock))

    assert run(scenario()).state == CANCELLED
    assert telegram.writes == []


def test_cancelled_while_sending_reports_the_reservation(relay, clock, telegram):
    seen = []

    async def cancel():
        seen.append(relay.cancel("a").state)

    telegram.during_send = cancel
    assert run(relay.send(order(clock))).state == SENT
    assert seen == [RESERVED]


@pytest.mark.parametrize("error, state", [
    (errors.ChatWriteForbiddenError(None), REJECTED),
    (errors.RPCError(None, "INTERNAL", 500), DOUBTFUL),
    (ConnectionError(), DOUBTFUL),
    (TimeoutError(), DOUBTFUL),
])
def test_only_an_explicit_no_counts_as_not_sent(relay, clock, telegram, error, state):
    telegram.fail[SEND] = error
    telegram.fail[messages.GetHistoryRequest] = ConnectionError()  # sin poder mirar el canal
    assert run(relay.send(order(clock))).state == state
    telegram.fail.clear()
    assert run(relay.send(order(clock))).state == state
    assert len(telegram.writes) == 1


def test_a_lost_answer_reconnects_before_looking(relay, clock, telegram):
    telegram.lose.add(SEND)
    assert run(relay.send(order(clock))).state == SENT
    telegram.lose.clear()
    assert run(relay.send(order(clock, "b"))).state == SENT
    assert telegram.connections == 2


@pytest.mark.parametrize("kind", [upload.SaveFilePartRequest, users.GetUsersRequest, channels.GetAdminedPublicChannelsRequest])
@pytest.mark.parametrize("error", [ConnectionError(), errors.RPCError(None, "INTERNAL", 500)])
def test_a_failure_before_sending_is_a_sure_no(relay, clock, telegram, kind, error):
    telegram.fail[kind] = error
    assert run(relay.send(order(clock))).state == REJECTED
    assert telegram.writes == []


def test_flood_wait_stops_everything_until_it_ends(relay, clock, telegram):
    telegram.fail[SEND] = errors.FloodWaitError(None, 300)
    assert run(relay.send(order(clock))).state == REJECTED
    telegram.fail.clear()
    calls = len(telegram.calls)
    assert run(relay.send(order(clock, "b"))).state == REJECTED
    run(relay.check())
    assert len(telegram.calls) == calls and not relay.health()["lista"]
    clock.now += 301
    assert run(relay.send(order(clock, "c"))).state == SENT


def test_flood_wait_survives_a_restart(relay, ledger, clock, telegram):
    telegram.fail[users.GetUsersRequest] = errors.FloodWaitError(None, 300)
    run(relay.check())
    telegram.fail.clear()
    again = Relay(ledger, lambda: telegram, now=clock, sleep=clock.sleep)
    assert run(again.send(order(clock))).state == REJECTED


def test_a_limited_account_rests_for_a_day(relay, clock, telegram):
    telegram.fail[SEND] = errors.PeerFloodError(None)
    run(relay.send(order(clock)))
    telegram.fail.clear()
    clock.now += 23 * 3600
    assert run(relay.send(order(clock, "b"))).state == REJECTED
    assert not relay.health()["avisar"]


def test_daily_limit(relay, ledger, clock, telegram, monkeypatch):
    monkeypatch.setattr(relevo, "MAX_PER_DAY", 1)
    run(relay.send(order(clock)))
    assert run(relay.send(order(clock, "b"))).reason == "tope diario"
    assert relay.health()["motivo"] == "tope diario"


def test_refuses_another_channel(relay, clock, telegram):
    assert run(relay.send(order(clock, channel="-100100100100"))).state == REJECTED
    assert telegram.writes == []


@pytest.mark.parametrize("error", [
    errors.AuthKeyUnregisteredError(None), errors.AuthKeyDuplicatedError(None), errors.SessionRevokedError(None),
])
def test_a_closed_session_asks_for_one_notice(relay, clock, telegram, error):
    run(relay.check())
    telegram.fail[users.GetUsersRequest] = error
    run(relay.check())
    health = relay.health()
    assert health["avisar"] and not health["lista"] and health["titular"] == OWNER_ID
    relay.notified()
    run(relay.check())
    assert not relay.health()["avisar"]
    # Autorizada otra vez: si vuelve a caer, se avisa de nuevo.
    telegram.fail.clear()
    run(relay.check())
    assert relay.health()["lista"]
    telegram.fail[users.GetUsersRequest] = error
    run(relay.check())
    assert relay.health()["avisar"]


def test_an_unknown_key_when_connecting_is_a_closed_session(relay, telegram):
    telegram.connect_error = errors.AuthKeyNotFound()
    run(relay.check())
    assert relay.health()["avisar"]


def test_a_network_outage_is_not_a_closed_session(relay, telegram):
    telegram.connect_error = ConnectionError()
    run(relay.check())
    assert not relay.health()["avisar"] and not relay.health()["lista"]


def test_without_a_session_nothing_connects(ledger, clock):
    relay = Relay(ledger, lambda: None, now=clock, sleep=clock.sleep)
    assert run(relay.send(order(clock))).reason == "sin sesión"
    assert not relay.health()["avisar"]


def test_a_dead_connection_is_replaced_once(relay, clock, telegram):
    run(relay.check())
    original, failures = FakeAccount.__call__, [ConnectionError()]

    async def flaky(self, request):
        if failures:
            raise failures.pop()
        return await original(self, request)

    type(telegram).__call__, restore = flaky, original
    try:
        assert run(relay.send(order(clock))).state == SENT
    finally:
        type(telegram).__call__ = restore
    assert telegram.connections == 2


def test_interrupted_while_sending_is_doubtful(relay, ledger, clock, telegram):
    async def scenario():
        started = asyncio.Event()

        async def hang():
            started.set()
            await asyncio.sleep(60)

        telegram.during_send = hang
        task = asyncio.create_task(relay.send(order(clock)))
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    run(scenario())
    assert ledger.get("a").state == DOUBTFUL


def test_logs_have_no_content_or_personal_data(relay, clock, telegram, caplog):
    caplog.set_level(logging.DEBUG)
    run(relay.send(order(clock)))
    telegram.fail[SEND] = errors.ChatWriteForbiddenError(None)
    run(relay.send(order(clock, "b")))
    assert "enviado" in caplog.text
    for private in ("texto", OWNER_NAME, str(OWNER_ID), "example.com", "usuario_x"):
        assert private not in caplog.text


def test_without_a_ledger_nothing_is_sent_and_the_bot_takes_over(relay, ledger, clock, telegram, monkeypatch):
    run(relay.check())

    def full(*args):
        raise sqlite3.OperationalError("database or disk is full")

    monkeypatch.setattr(ledger, "accept", full)
    assert run(relay.send(order(clock))).state == REJECTED
    assert telegram.writes == [] and not relay.health()["lista"]
    monkeypatch.undo()
    run(relay.check())
    assert relay.health()["lista"] and run(relay.send(order(clock, "b"))).state == SENT
