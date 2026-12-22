import asyncio
import os
import stat
import subprocess

import pytest
from telethon import errors
from telethon.tl import types
from telethon.tl.functions import auth, messages, updates

from mensajero import login as login_module
from mensajero import session, terminal
from mensajero.gateway import Gateway, UnknownDelivery
from mensajero.login import MAX_ATTEMPTS, log_in
from mensajero.terminal import UserError, ask_hidden

PHONE, CODE, PASSWORD = "+34000000000", "12345", "secreta"


class FakeClient:
    def __init__(self, authorized=False, password=False, wrong_codes=0):
        self.authorized, self.password, self.wrong_codes = authorized, password, wrong_codes
        self.codes_requested = self.sign_ins = 0

    async def is_user_authorized(self):
        return self.authorized

    async def send_code_request(self, phone):
        assert phone == PHONE
        self.codes_requested += 1

    async def sign_in(self, phone=None, code=None, password=None):
        self.sign_ins += 1
        if password:
            assert password == PASSWORD
            self.authorized = True
            return
        if self.wrong_codes:
            self.wrong_codes -= 1
            raise errors.PhoneCodeInvalidError(None)
        if self.password:
            raise errors.SessionPasswordNeededError(None)
        self.authorized = True


def answer(prompt):
    if prompt.startswith("Tel"):
        return PHONE
    return CODE if prompt.startswith("Cód") else PASSWORD


@pytest.mark.parametrize("options", [{}, {"password": True}, {"wrong_codes": 2}])
def test_log_in_without_showing_secrets(options, capsys):
    client = FakeClient(**options)
    assert asyncio.run(log_in(client, answer)) is True
    assert client.authorized and client.codes_requested == 1
    shown = "".join(capsys.readouterr())
    assert not any(secret in shown for secret in (PHONE, CODE, PASSWORD))


def test_existing_session_asks_nothing():
    client = FakeClient(authorized=True)
    assert asyncio.run(log_in(client, lambda _: pytest.fail("no debe preguntar"))) is False
    assert not client.codes_requested


def test_wrong_code_is_not_retried_forever():
    client = FakeClient(wrong_codes=99)
    with pytest.raises(UserError):
        asyncio.run(log_in(client, answer))
    assert client.sign_ins == MAX_ATTEMPTS and client.codes_requested == 1


@pytest.mark.parametrize("error, expected", [
    (errors.FloodWaitError(None, 600), "600 segundos"),
    (RuntimeError(PHONE), "RuntimeError"),
])
def test_main_errors_do_not_leak(monkeypatch, capsys, error, expected):
    async def broken():
        raise error

    monkeypatch.setattr(login_module, "run", broken)
    assert login_module.main() == 1
    out = capsys.readouterr().out
    assert expected in out and PHONE not in out


def test_refuses_to_ask_when_typing_would_be_visible(monkeypatch):
    monkeypatch.setattr(terminal.sys.stdin, "isatty", lambda: False, raising=False)
    with pytest.raises(UserError, match="PowerShell"):
        ask_hidden("Código")


def test_session_cannot_live_in_a_repository(monkeypatch, tmp_path):
    (tmp_path / ".git").write_text("gitdir: x")
    monkeypatch.setenv("MENSAJERO_SESION", str(tmp_path / "sub" / "a.session"))
    with pytest.raises(UserError, match="repositorio"):
        session.session_path()


def test_default_session_is_outside_the_repository(monkeypatch):
    monkeypatch.delenv("MENSAJERO_SESION", raising=False)
    assert session.session_path().name == "mensajero.session"


def test_folder_with_other_files_is_left_alone(tmp_path):
    (tmp_path / "fotos.zip").touch()
    with pytest.raises(UserError, match="otros archivos"):
        session.protect_folder(tmp_path / "mensajero.session")


def test_only_the_user_can_open_the_session(tmp_path):
    path = tmp_path / "privada" / "mensajero.session"
    session.protect_folder(path)
    path.write_text("x")
    session.protect_folder(path)
    if os.name == "nt":
        acl = subprocess.run(["icacls", str(path)], capture_output=True, text=True, check=True).stdout
        assert acl.count(":(") == 1 and "(F)" in acl
    else:
        assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert path.read_text() == "x"


def test_login_stops_if_permissions_fail(monkeypatch, tmp_path):
    def broken(*args, **kwargs):
        raise OSError

    monkeypatch.setattr(session, "_restrict_windows", broken)
    monkeypatch.setattr(session.Path, "chmod", broken)
    with pytest.raises(UserError, match="permisos"):
        session.protect_folder(tmp_path / "privada" / "mensajero.session")


def test_client_does_not_retry_nor_listen_to_chats(monkeypatch, tmp_path):
    monkeypatch.setenv("TELEGRAM_API_ID", "1")
    monkeypatch.setenv("TELEGRAM_API_HASH", "x")

    async def go():
        client = session.build_client(tmp_path / "a.session")
        try:
            return (client._request_retries, client.flood_sleep_threshold, client._auto_reconnect,
                    client._no_updates, client.session.save_entities)
        finally:
            await client.disconnect()

    assert asyncio.run(go()) == (0, 0, False, True, False)


class FakeNetwork:
    """Sustituye la conexión del cliente real de Telethon."""

    def __init__(self, migrations):
        self.migrations = list(migrations)
        self.requests = []

    def send(self, request, ordered=False):
        request = getattr(request, "query", request)
        self.requests.append(request)
        future = asyncio.get_running_loop().create_future()
        try:
            future.set_result(self._answer(request))
        except Exception as exc:
            future.set_exception(exc)
        return future

    def _answer(self, request):
        if isinstance(request, updates.GetStateRequest):
            raise errors.AuthKeyUnregisteredError(None)
        if isinstance(request, auth.SendCodeRequest):
            if self.migrations:
                raise self.migrations.pop(0)
            return types.auth.SentCode(types.auth.SentCodeTypeApp(5), "hash")
        raise errors.ServerError(None, "INTERNAL")

    def count(self, kind):
        return sum(isinstance(r, kind) for r in self.requests)


async def _real_client(monkeypatch, tmp_path, network):
    monkeypatch.setenv("TELEGRAM_API_ID", "1")
    monkeypatch.setenv("TELEGRAM_API_HASH", "x")
    client = session.build_client(tmp_path / "a.session")
    centres = []

    async def switch(new_dc):
        centres.append(new_dc)

    monkeypatch.setattr(client, "_switch_dc", switch)
    monkeypatch.setattr(client, "_sender", network)
    return client, centres


@pytest.mark.parametrize("migration", [errors.PhoneMigrateError(None, 4), errors.NetworkMigrateError(None, 4)])
def test_first_login_follows_the_account_to_its_data_centre(monkeypatch, tmp_path, migration):
    network = FakeNetwork([migration])

    async def go():
        client, centres = await _real_client(monkeypatch, tmp_path, network)
        await login_module.request_code(client, PHONE)
        client.session.close()
        return centres

    assert asyncio.run(go()) == [4]
    assert network.count(auth.SendCodeRequest) == 2


def test_data_centre_is_followed_only_once(monkeypatch, tmp_path):
    network = FakeNetwork([errors.PhoneMigrateError(None, 4), errors.PhoneMigrateError(None, 2)])

    async def go():
        client, _ = await _real_client(monkeypatch, tmp_path, network)
        try:
            await login_module.request_code(client, PHONE)
        finally:
            client.session.close()

    with pytest.raises(errors.PhoneMigrateError):
        asyncio.run(go())
    assert network.count(auth.SendCodeRequest) == 2


def test_real_client_never_repeats_a_send(monkeypatch, tmp_path):
    network = FakeNetwork([])

    async def go():
        client, _ = await _real_client(monkeypatch, tmp_path, network)
        gateway = Gateway(client)
        await gateway.open_target(None)
        try:
            await gateway.copy(types.Message(id=5, peer_id=types.PeerChannel(1), date=None, message="x"))
        finally:
            client.session.close()

    with pytest.raises(UnknownDelivery):
        asyncio.run(go())
    assert network.count(messages.SendMessageRequest) == 1


@pytest.mark.skipif(os.name != "nt", reason="permisos de Windows")
def test_permissions_of_other_users_are_removed(tmp_path):
    folder = tmp_path / "previa"
    folder.mkdir()
    path = folder / "mensajero.session"
    path.write_text("x")
    for item in (folder, path):
        subprocess.run(["icacls", str(item), "/grant", "*S-1-1-0:R"], capture_output=True, check=True)
    session.protect_folder(path)
    for item in (folder, path):
        acl = subprocess.run(["icacls", str(item)], capture_output=True, text=True, check=True).stdout
        assert acl.count(":(") == 1 and "(F)" in acl
