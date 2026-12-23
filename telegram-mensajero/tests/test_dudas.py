"""Un envío dudoso se resuelve mirando el canal principal: o salió, o sale una vez más."""

import asyncio
from datetime import datetime, timezone

import pytest
from telethon import errors
from telethon.tl import types
from telethon.tl.functions import messages, upload

from mensajero import relevo
from mensajero.canal import MainChannel, NotReady
from mensajero.registro import DOUBTFUL, LOST, PREPARING, REJECTED, SENT, Ledger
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
    entry = run(relay.send(order(clock)))
    assert (entry.state, entry.message_id, entry.final) == (SENT, 900, True)
    assert len(telegram.writes) == 1
    assert [r.peer.channel_id for r in telegram.of(READ)] == [MAIN_ID]


def test_not_in_the_channel_goes_out_once_with_the_same_identifier(relay, clock, telegram):
    telegram.fail_once[SEND] = ConnectionError()
    entry = run(relay.send(order(clock)))
    assert (entry.state, entry.message_id) == (SENT, 900)
    first, second = telegram.writes
    assert first.random_id == second.random_id and len(telegram.sent) == 1
    assert second.entities == first.entities and second.media.file.parts == first.media.file.parts


def test_an_identical_older_post_is_not_mistaken_for_it(relay, clock, telegram):
    assert run(relay.send(order(clock, "antes"))).message_id == 900
    telegram.fail_once[SEND] = ConnectionError()
    assert run(relay.send(order(clock))).message_id == 901


def test_it_is_never_sent_a_third_time(relay, clock, telegram):
    telegram.fail[SEND] = ConnectionError()
    entry = run(relay.send(order(clock)))
    assert (entry.state, entry.final) == (DOUBTFUL, False)
    telegram.fail.clear()
    run(relay._resolve_doubts())
    assert not relay.ledger.get("a").final
    clock.now += relevo.REPEAT_SECONDS
    run(relay._resolve_doubts())
    # Repetido y sin verse: no se sabe, y no se intenta más.
    entry = relay.ledger.get("a")
    assert (entry.state, entry.final) == (DOUBTFUL, True)
    run(relay._resolve_doubts())
    assert len(telegram.writes) == 2 and telegram.sent == {}


def test_the_second_one_also_counts_if_its_answer_is_lost(relay, clock, telegram):
    telegram.fail_once[SEND] = ConnectionError()
    telegram.lose.add(SEND)
    assert not run(relay.send(order(clock))).final
    run(relay._resolve_doubts())
    assert relay.ledger.get("a").state == SENT
    assert len(telegram.sent) == 1


@pytest.mark.parametrize("appears", [True, False])
def test_a_repeated_identifier_is_not_taken_as_sent_until_it_is_seen(relay, clock, telegram, appears):
    """Solo dice que Telegram tiene la petición, no que haya terminado bien."""
    telegram.hide = True  # el canal aún no lo enseña
    telegram.lose.add(SEND)
    original = telegram._answer

    def answer(request):
        if isinstance(request, SEND) and telegram.sent:
            raise errors.RandomIdDuplicateError(None)
        return original(request)

    telegram._answer = answer
    entry = run(relay.send(order(clock)))
    assert (entry.state, entry.final) == (DOUBTFUL, False)
    telegram.hide = not appears
    clock.now += relevo.REPEAT_SECONDS
    run(relay._resolve_doubts())
    entry = relay.ledger.get("a")
    assert (entry.state, entry.message_id, entry.final) == ((SENT, 900, True) if appears else (DOUBTFUL, None, True))
    assert len(telegram.writes) == 2


def test_too_late_while_getting_ready_is_not_sent_again(relay, clock, telegram):
    telegram.fail_once[SEND] = ConnectionError()
    telegram.fail[READ] = ConnectionError()
    run(relay.send(order(clock)))
    telegram.fail.clear()
    clock.now = relay.ledger.doubts()[0].created + relevo.REPEAT_SECONDS - 1
    original = telegram._answer

    def slow_upload(request):
        if isinstance(request, upload.SaveFilePartRequest):
            clock.now += 5
        return original(request)

    telegram._answer = slow_upload
    run(relay._resolve_doubts())
    assert relay.ledger.get("a").state == LOST and len(telegram.writes) == 1


@pytest.mark.parametrize("error", [errors.ChatWriteForbiddenError(None), errors.FloodWaitError(None, 300)])
def test_a_no_to_the_second_one_is_final(relay, clock, telegram, error):
    telegram.fail_once[SEND] = ConnectionError()
    telegram.before_second = lambda: telegram.fail.update({SEND: error})
    assert run(relay.send(order(clock))).state == LOST


def test_an_old_one_is_looked_for_but_not_sent_again(relay, clock, telegram):
    telegram.fail_once[SEND] = ConnectionError()
    telegram.fail[READ] = ConnectionError()
    assert not run(relay.send(order(clock))).final
    telegram.fail.clear()
    clock.now += relevo.REPEAT_SECONDS
    run(relay._resolve_doubts())
    assert relay.ledger.get("a").state == LOST and len(telegram.writes) == 1


def test_if_it_cannot_be_known_it_stays_doubtful_for_good(relay, clock, telegram):
    telegram.fail_once[SEND] = ConnectionError()
    telegram.fail[READ] = ConnectionError()
    run(relay.send(order(clock)))
    clock.now += relevo.GIVE_UP_SECONDS
    run(relay._resolve_doubts())
    entry = relay.ledger.get("a")
    assert (entry.state, entry.final) == (DOUBTFUL, True) and relay.ledger.doubts() == []
    assert len(telegram.writes) == 1


def test_a_restart_while_sending_is_resolved_afterwards(path, clock, telegram):
    ledger = Ledger(path, now=clock)
    ledger.accept("a", order(clock).pack())
    ledger.reserve("a", 77, clock() + 25)
    ledger.close()
    again = start(path, clock, telegram)
    assert not again.ledger.get("a").final
    run(again._resolve_doubts())
    assert again.ledger.get("a").state == SENT and [w.random_id for w in telegram.writes] == [77]
    again.ledger.close()


def test_a_restart_before_sending_is_a_sure_no(path, clock, telegram):
    ledger = Ledger(path, now=clock)
    ledger.accept("a", b"{}")
    assert ledger.get("a").state == PREPARING
    ledger.close()
    again = start(path, clock, telegram)
    assert again.ledger.get("a").state == REJECTED and again.ledger.doubts() == []
    again.ledger.close()


def test_watch_resolves_what_was_left(relay, clock, telegram):
    telegram.fail_once[SEND] = ConnectionError()
    telegram.fail[READ] = ConnectionError()
    run(relay.send(order(clock)))
    telegram.fail.clear()

    async def one_round():
        task = asyncio.create_task(relay.watch())
        while relay.ledger.doubts():
            await asyncio.sleep(0)
        task.cancel()

    run(asyncio.wait_for(one_round(), 5))
    assert relay.ledger.get("a").state == SENT and len(telegram.sent) == 1


def test_the_post_is_forgotten_once_it_is_settled(relay, clock, telegram):
    telegram.fail_once[SEND] = ConnectionError()
    run(relay.send(order(clock)))
    assert relay.ledger._db.execute("SELECT count(*) FROM envios WHERE post IS NOT NULL").fetchone()[0] == 0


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


@pytest.mark.parametrize("history", [[], [at(3, 120, "otro")]])
def test_not_seeing_back_far_enough_proves_nothing(history):
    with pytest.raises(NotReady):
        find(history)
