import argparse
import asyncio

import pytest
from telethon import errors
from telethon.tl.functions import messages

from mensajero import probe as probe_module
from mensajero.gateway import Gateway, WaitRequired
from mensajero.probe import OK, UNKNOWN, WAIT, message_id, probe
from mensajero.terminal import UserError
from tests.fakes import SOURCE_LINK, TEST_LINK, FakeTelegram, post


def run(telegram, *, send, target=TEST_LINK):
    async def go():
        gateway = Gateway(telegram)
        await gateway.open_source(SOURCE_LINK)
        await gateway.open_target(target)
        return await probe(gateway, 5, send=send, saved_messages=target is None, pause=0)

    return asyncio.run(go())


def test_simulation_sends_nothing(capsys):
    telegram = FakeTelegram()
    assert run(telegram, send=False) == OK
    assert not telegram.writes
    assert "Simulación: no se ha enviado nada" in capsys.readouterr().out


def test_sends_both_and_reports_each(capsys):
    telegram = FakeTelegram()
    plain = [e for e in post().entities if type(e).__name__ != "MessageEntityCustomEmoji"]
    telegram.change[messages.ForwardMessagesRequest] = {"entities": plain}
    assert run(telegram, send=True) == OK
    assert len(telegram.writes) == 2
    out = capsys.readouterr().out
    assert "Sirve para publicar: (b) Copia." in out
    assert "Teclado" not in out


def test_rejected_forward_still_tries_the_copy(capsys):
    telegram = FakeTelegram()
    telegram.fail[messages.ForwardMessagesRequest] = errors.ChatForwardsRestrictedError(None)
    assert run(telegram, send=True) == OK
    assert "No enviado: ChatForwardsRestrictedError" in capsys.readouterr().out
    assert len(telegram.sent) == 1


def test_unknown_delivery_stops_the_probe():
    telegram = FakeTelegram()
    telegram.fail[messages.ForwardMessagesRequest] = ConnectionError()
    assert run(telegram, send=True) == UNKNOWN
    assert len(telegram.writes) == 1


def test_flood_wait_stops_the_probe():
    telegram = FakeTelegram()
    telegram.fail[messages.ForwardMessagesRequest] = errors.FloodWaitError(None, 90)
    with pytest.raises(WaitRequired) as caught:
        run(telegram, send=True)
    assert caught.value.seconds == 90 and len(telegram.writes) == 1


def test_source_without_icons_is_not_a_valid_test():
    telegram = FakeTelegram(post(entities=None))
    with pytest.raises(UserError, match="iconos"):
        run(telegram, send=True)
    assert not telegram.writes


def test_saved_messages_warns_about_false_positive(capsys):
    run(FakeTelegram(premium=False), send=False, target=None)
    out = capsys.readouterr().out
    assert "Premium: no" in out and "repite la prueba en un canal privado" in out


@pytest.mark.parametrize("value", ["45", "https://t.me/c/123/45", "t.me/c/123/6/45", "https://t.me/c/123/45?single"])
def test_message_id(value):
    assert message_id(value) == 45


@pytest.mark.parametrize("value", ["", "0", "-4", "hola", "https://example.com/45"])
def test_bad_message_id(value):
    with pytest.raises(argparse.ArgumentTypeError):
        message_id(value)


def test_main_hides_error_details(monkeypatch, capsys):
    async def broken(args):
        raise RuntimeError("dato privado")

    monkeypatch.setattr(probe_module, "run", broken)
    monkeypatch.setattr("sys.argv", ["probe", "--mensaje", "5"])
    assert probe_module.main() == 1
    assert "dato privado" not in capsys.readouterr().out


def test_main_reports_the_wait(monkeypatch, capsys):
    async def waiting(args):
        assert args.enviar is False
        raise WaitRequired(90)

    monkeypatch.setattr(probe_module, "run", waiting)
    monkeypatch.setattr("sys.argv", ["probe", "--mensaje", "5"])
    assert probe_module.main() == WAIT
    assert "90 segundos" in capsys.readouterr().out
