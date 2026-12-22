import argparse
import asyncio

import pytest
from telethon import errors
from telethon.tl.functions import channels, messages

from mensajero import probe as probe_module
from mensajero.gateway import AccountLimited, Gateway, WaitRequired
from mensajero.probe import OK, UNKNOWN, UNVERIFIED, WAIT, message_link, probe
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


def test_saved_messages_never_decides(capsys):
    assert run(FakeTelegram(), send=True, target=None) == OK
    out = capsys.readouterr().out
    assert "Muestra remitente: no se sabe" in out and "Muestra remitente: no\n" not in out
    assert "Sirve para publicar: sin decidir" in out


@pytest.mark.parametrize("error, detail", [
    (ConnectionError(), "No hay conexión"), (errors.FloodWaitError(None, 90), "90 segundos"), (ValueError("x"), "ValueError"),
])
def test_says_it_was_sent_when_it_cannot_be_read(error, detail, capsys):
    telegram = FakeTelegram()

    async def invoke(request):
        if telegram.sent and isinstance(request, channels.GetMessagesRequest):
            raise error
        return await telegram(request)

    assert run(invoke, send=True) == UNVERIFIED
    out = capsys.readouterr().out
    assert "Enviado, pero no se ha podido comprobar" in out and detail in out
    assert len(telegram.writes) == 1


def test_account_limit_stops_the_probe():
    telegram = FakeTelegram()
    telegram.fail[messages.ForwardMessagesRequest] = errors.PeerFloodError(None)
    with pytest.raises(AccountLimited):
        run(telegram, send=True)
    assert len(telegram.writes) == 1


@pytest.mark.parametrize("value, expected", [
    ("45", (None, 45)),
    ("https://t.me/c/123/45", ("123", 45)),
    ("t.me/c/123/6/45", ("123", 45)),
    ("https://t.me/c/123/45?single", ("123", 45)),
    ("https://t.me/c/123/45?thread=6", ("123", 45)),
    ("https://t.me/admin_chat/45", ("admin_chat", 45)),
])
def test_message_link(value, expected):
    assert message_link(value) == expected


@pytest.mark.parametrize("value", [
    "", "0", "-4", "hola", "https://example.com/45", "https://t.me/c/45", "https://t.me/+abcdef/45",
    "https://t.me/admin_chat/45?comment=7",
])
def test_bad_message_link(value):
    with pytest.raises(argparse.ArgumentTypeError):
        message_link(value)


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
