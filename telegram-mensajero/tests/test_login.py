import asyncio
import datetime

import pytest
import segno
from telethon import errors, functions
from telethon.tl import types
from telethon.tl.functions import auth, updates

from mensajero import login, network, session
from mensajero.login import MAX_PASSWORD_ATTEMPTS, MAX_QR_CODES, log_in, qr_text
from mensajero.terminal import UserError

PASSWORD = "secreta"
API_ID, API_HASH = 12345, "0123456789abcdef0123456789abcdef"


def token(number=1, seconds=30):
    expires = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(seconds=seconds)
    return types.auth.LoginToken(expires, b"token%d" % number)


SUCCESS = types.auth.LoginTokenSuccess(types.auth.Authorization(types.User(id=1)))
NEEDS_PASSWORD = errors.SessionPasswordNeededError(None)


class Network:
    """Sustituye la conexión del cliente real de Telethon. `script`: respuestas a
    cada petición de QR; «escanea» hace llegar el aviso de que se ha escaneado."""

    def __init__(self, *script):
        self.script = list(script)
        self.requests = []
        self.client = None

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
        match request:
            case auth.ExportLoginTokenRequest() | auth.ImportLoginTokenRequest():
                step = self.script.pop(0)
                if step == "escanea":
                    asyncio.get_running_loop().call_later(0.01, self._scanned)
                    return token(len(self.requests))
                if isinstance(step, Exception):
                    raise step
                return step
            case updates.GetStateRequest():
                return types.updates.State(1, 1, datetime.datetime.now(datetime.timezone.utc), 1, 0)
            case updates.GetDifferenceRequest():
                return types.updates.DifferenceEmpty(datetime.datetime.now(datetime.timezone.utc), 1)
        raise AssertionError(type(request).__name__)

    def _scanned(self):
        for callback, _ in self.client.list_event_handlers():
            asyncio.ensure_future(callback(types.UpdateLoginToken()))

    def count(self, kind):
        return sum(isinstance(r, kind) for r in self.requests)


def run(monkeypatch, tmp_path, network, ask=lambda _: pytest.fail("no debe preguntar"), wrong_passwords=0):
    """Con el cliente real: la caducidad y el aviso los gestiona Telethon."""
    monkeypatch.setattr(login, "_seconds_left", lambda expires: 0.05)
    shown, passwords, centres = [], [], []

    async def go():
        client = network.client = session.build_client(tmp_path / "a.session", API_ID, API_HASH, login=True)

        async def sign_in(password):
            passwords.append(password)
            if len(passwords) <= wrong_passwords:
                raise errors.PasswordHashInvalidError(None)

        async def switch(centre):
            centres.append(centre)

        monkeypatch.setattr(client, "_sender", network)
        monkeypatch.setattr(client, "_switch_dc", switch)
        monkeypatch.setattr(client, "sign_in", sign_in)
        try:
            await log_in(client, shown.append, ask)
        finally:
            client.session.close()

    asyncio.run(go())
    return shown, passwords, centres


def test_scanning_is_enough(monkeypatch, tmp_path):
    shown, passwords, _ = run(monkeypatch, tmp_path, Network("escanea", SUCCESS))
    assert len(shown) == 1 and shown[0].startswith("tg://login?token=")
    assert not passwords


def test_expired_code_is_renewed(monkeypatch, tmp_path):
    network = Network(token(1), token(2), "escanea", SUCCESS)
    shown, _, _ = run(monkeypatch, tmp_path, network)
    assert len(set(shown)) == 3


def test_codes_are_not_renewed_forever(monkeypatch, tmp_path):
    network = Network(*(token(n) for n in range(MAX_QR_CODES + 5)))
    with pytest.raises(UserError, match="doble clic"):
        run(monkeypatch, tmp_path, network)
    assert network.count(auth.ExportLoginTokenRequest) == MAX_QR_CODES


def test_scan_between_two_codes_is_not_lost(monkeypatch, tmp_path):
    shown, _, _ = run(monkeypatch, tmp_path, Network(token(), SUCCESS))
    assert len(shown) == 1


def test_password_is_asked_after_a_scan_between_two_codes(monkeypatch, tmp_path):
    _, passwords, _ = run(monkeypatch, tmp_path, Network(token(), NEEDS_PASSWORD), lambda _: PASSWORD)
    assert passwords == [PASSWORD]


def test_account_in_another_data_centre(monkeypatch, tmp_path):
    network = Network("escanea", types.auth.LoginTokenMigrateTo(4, b"x"), SUCCESS)
    assert run(monkeypatch, tmp_path, network)[2] == [4]
    network = Network(token(), types.auth.LoginTokenMigrateTo(4, b"x"), SUCCESS)
    assert run(monkeypatch, tmp_path, network)[2] == [4]
    assert network.count(functions.auth.ImportLoginTokenRequest) == 1


@pytest.mark.parametrize("wrong", [0, 2])
def test_two_step_password(monkeypatch, tmp_path, capsys, wrong):
    network = Network("escanea", NEEDS_PASSWORD)
    _, passwords, _ = run(monkeypatch, tmp_path, network, lambda _: PASSWORD, wrong_passwords=wrong)
    assert len(passwords) == wrong + 1
    assert PASSWORD not in "".join(capsys.readouterr())


def test_wrong_password_is_not_retried_forever(monkeypatch, tmp_path):
    asked = []
    with pytest.raises(UserError, match="Demasiados"):
        run(monkeypatch, tmp_path, Network("escanea", NEEDS_PASSWORD),
            lambda text: asked.append(text) or PASSWORD, wrong_passwords=99)
    assert len(asked) == MAX_PASSWORD_ATTEMPTS


def test_silence_after_scanning_is_a_network_failure(monkeypatch, tmp_path):
    monkeypatch.setattr(network, "CONNECT_SECONDS", 0.2)
    silent = Network("escanea")
    answer = silent.send

    def send(request, ordered=False):
        if silent.count(auth.ExportLoginTokenRequest):
            return asyncio.get_running_loop().create_future()
        return answer(request)

    silent.send = send
    with pytest.raises(ConnectionError):
        run(monkeypatch, tmp_path, silent)


@pytest.mark.parametrize("offset, expected", [(20, 20), (-300, 25), (3000, 25)])
def test_a_wrong_pc_clock_does_not_burn_codes(offset, expected):
    expires = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(seconds=offset)
    assert login._seconds_left(expires) == pytest.approx(expected, abs=1)


def test_qr_shows_every_module_with_its_own_colours():
    url = "tg://login?token=abc"
    matrix = [list(row) for row in segno.make(url, error="l", micro=False).matrix_iter(border=2)]
    rows = []
    for line in qr_text(url).splitlines():
        cells = line.split("▀")[:-1]
        rows.append(["38;2;0;0;0" in cell for cell in cells])
        rows.append(["48;2;0;0;0" in cell for cell in cells])
    assert [[bool(v) for v in row] for row in matrix] == rows[:len(matrix)]
    assert not any(any(row) for row in rows[len(matrix):])
