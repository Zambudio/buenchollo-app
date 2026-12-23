"""Recorrido completo con Telegram simulado: lo que hace el doble clic."""

import re
import types as python_types

import pytest
from telethon import errors
from telethon.tl import types
from telethon.tl.functions import channels, messages, updates

from mensajero import assistant, session, trial
from mensajero.terminal import UserError
from tests.fakes import (
    ADMIN_ID, OWNER_ID, OWNER_NAME, OWNER_PHONE, TEST_ID, FakeTelegram, admin_chat, main_channel,
)

API_ID, API_HASH, COMMIT = 1234567, "0123456789abcdef0123456789abcdef", "a" * 40


class Account(FakeTelegram):
    """Cuenta simulada con su inicio de sesión."""

    def __init__(self, **options):
        super().__init__(**options)
        self.authorized = False
        self.logins = self.key_requests = 0
        self.login_errors = []
        self.connect_error = None
        self.listening = []

    def client(self, path, api_id, api_hash, *, login):
        assert (api_id, api_hash) == (API_ID, API_HASH)
        self.listening.append(login)
        path.touch()
        return Client(self)


class Client:
    def __init__(self, account):
        self.account = account
        self.session = python_types.SimpleNamespace(close=lambda: None)

    async def connect(self):
        if self.account.connect_error:
            raise self.account.connect_error

    async def disconnect(self):
        pass

    async def __call__(self, request):
        if isinstance(request, updates.GetStateRequest):
            if not self.account.authorized:
                raise errors.AuthKeyUnregisteredError(None)
            return None
        assert self.account.authorized
        return await self.account(request)


@pytest.fixture
def account(monkeypatch, tmp_path):
    account = Account()

    async def log_in(client):
        account.logins += 1
        if account.login_errors:
            raise account.login_errors.pop(0)
        account.authorized = True

    def ask_keys():
        account.key_requests += 1
        return API_ID, API_HASH

    monkeypatch.setenv("MENSAJERO_SESION", str(tmp_path / "privada" / "mensajero.session"))
    monkeypatch.setenv("MENSAJERO_COMMIT", COMMIT)
    monkeypatch.setattr(assistant, "build_client", account.client)
    monkeypatch.setattr(assistant, "log_in", log_in)
    monkeypatch.setattr(assistant, "ask_keys", ask_keys)
    monkeypatch.setattr(assistant, "require_console", lambda: None)
    monkeypatch.setattr(trial, "PAUSE_SECONDS", 0)
    account.folder = tmp_path / "privada"
    return account


def report(account):
    return (account.folder / session.REPORT_FILE).read_text(encoding="utf-8")


def test_everything_in_one_go(account):
    assert assistant.main() == 0
    assert len(account.of(channels.CreateChannelRequest)) == 1 and len(account.writes) == 3
    text = report(account)
    assert "Estado: terminado" in text and COMMIT in text
    assert "Conserva los iconos animados: reenvío sin remitente y copia" in text
    assert "No muestra remitente: reenvío sin remitente y copia" in text
    assert "Método recomendado: reenvío sin remitente" in text
    assert "Dispositivos" in text and "Eliminar canal" in text


def test_only_listens_to_updates_while_logging_in(account):
    assistant.main()
    assert account.listening == [False, True, False]


def test_finished_run_does_nothing_more(account, capsys):
    assistant.main()
    account.calls.clear()
    capsys.readouterr()
    assert assistant.main() == 0
    assert not account.calls and account.logins == account.key_requests == 1
    assert "Método recomendado" in capsys.readouterr().out


def test_a_session_moved_to_the_service_can_be_authorised_again(account):
    assistant.main()
    session.session_path().unlink()
    account.authorized = False
    account.calls.clear()
    assert assistant.main() == 0
    assert account.logins == 2 and account.key_requests == 1
    assert session.session_path().exists() and account.writes == []


def test_only_writes_in_its_own_channel(account):
    account.channels = {c.id: c for c in (admin_chat(), main_channel())}
    assert assistant.main() == 0
    assert {(getattr(w, "to_peer", None) or w.peer).channel_id for w in account.writes} == {TEST_ID}


# ── Reanudación ───────────────────────────────────────────────────────────────

def test_resumes_after_the_keys(account):
    account.login_errors = [UserError("nadie lo ha escaneado")]
    assert assistant.main() == 1
    assert "Se quedó en: inicio de sesión" in report(account)
    assert assistant.main() == 0
    assert account.key_requests == 1 and account.logins == 2


@pytest.mark.parametrize("kind", [
    messages.SendMessageRequest, messages.ForwardMessagesRequest, channels.GetMessagesRequest,
])
@pytest.mark.parametrize("error", [ConnectionError(), errors.FloodWaitError(None, 77), RuntimeError(OWNER_PHONE)])
def test_resumes_the_trial_with_the_same_channel(account, kind, error):
    account.fail[kind] = error
    assert assistant.main() == 1
    account.fail.clear()
    assert assistant.main() == 0
    assert account.logins == account.key_requests == 1
    assert len(account.of(channels.CreateChannelRequest)) == 1
    assert "Estado: terminado" in report(account)


def test_finished_steps_are_not_sent_again(account):
    account.fail[messages.ForwardMessagesRequest] = errors.ServerError(None, "INTERNAL")
    assistant.main()
    account.fail.clear()
    assistant.main()
    assert len(account.of(messages.SendMessageRequest)) == 2  # el original y la copia
    assert len(account.of(messages.ForwardMessagesRequest)) == 2


def test_message_already_sent_is_checked_instead_of_repeated(account, monkeypatch):
    forwarded = []
    answer = account._answer

    def fails_after_forward(request):
        if isinstance(request, channels.GetMessagesRequest) and account.of(messages.ForwardMessagesRequest) \
                and not forwarded:
            forwarded.append(1)
            raise ConnectionError
        return answer(request)

    monkeypatch.setattr(account, "_answer", fails_after_forward)
    assert assistant.main() == 1
    assert assistant.main() == 0
    assert len(account.of(messages.ForwardMessagesRequest)) == 1


def test_wait_is_reported_and_nothing_else_is_sent(account, capsys):
    account.fail[messages.ForwardMessagesRequest] = errors.FloodWaitError(None, 77)
    assert assistant.main() == 1
    assert "77 segundos" in capsys.readouterr().out and "77 segundos" in report(account)
    assert len(account.writes) == 2


# ── Canal único ───────────────────────────────────────────────────────────────

def test_channel_created_without_answer_is_found_and_reused(account):
    account.lose.add(channels.CreateChannelRequest)
    assert assistant.main() == 1
    account.lose.clear()
    assert assistant.main() == 0
    assert len(account.of(channels.CreateChannelRequest)) == 1 and list(account.channels) == [TEST_ID]


def test_rejected_creation_is_tried_again_next_time(account):
    account.fail[channels.CreateChannelRequest] = errors.ChannelsTooMuchError(None)
    assert assistant.main() == 1
    assert "ChannelsTooMuchError" in report(account)
    account.fail.clear()
    assert assistant.main() == 0
    assert "otro canal vacío" not in report(account)


def test_owner_is_told_if_a_second_empty_channel_is_possible(account):
    account.fail[channels.CreateChannelRequest] = ConnectionError()
    assistant.main()
    account.fail.clear()
    assert assistant.main() == 0
    assert "otro canal vacío" in report(account)


@pytest.mark.parametrize("error", [errors.FloodWaitError(None, 9), errors.UserRestrictedError(None)])
def test_refused_creation_does_not_warn_of_another_channel(account, error):
    account.fail[channels.CreateChannelRequest] = error
    assert assistant.main() == 1
    account.fail.clear()
    assert assistant.main() == 0
    assert "otro canal vacío" not in report(account)


def test_someone_in_the_channel_moves_the_trial_to_a_new_one(account):
    account.fail[messages.ForwardMessagesRequest] = ConnectionError()
    assistant.main()
    account.fail.clear()
    account.members[TEST_ID] = 2
    before = len(account.writes)
    assert assistant.main() == 0
    assert {(getattr(w, "to_peer", None) or w.peer).channel_id for w in account.writes[before:]} == {TEST_ID + 1}
    assert "canal de prueba anterior" in report(account)


def test_channel_with_members_is_not_adopted_after_a_doubtful_creation(account):
    account.lose.add(channels.CreateChannelRequest)
    assistant.main()
    account.lose.clear()
    account.members[TEST_ID] = 500
    assert assistant.main() == 0
    assert all((getattr(w, "to_peer", None) or w.peer).channel_id == TEST_ID + 1 for w in account.writes)


def test_deleted_channel_starts_the_trial_again(account):
    account.fail[messages.ForwardMessagesRequest] = ConnectionError()
    assistant.main()
    account.fail.clear()
    account.channels.clear()
    assert assistant.main() == 0
    assert len(account.of(channels.CreateChannelRequest)) == 2
    assert account.writes[-1].peer.channel_id == TEST_ID + 1


def test_edited_state_cannot_redirect_the_trial(account):
    account.fail[messages.ForwardMessagesRequest] = ConnectionError()
    assistant.main()
    account.fail.clear()
    account.channels[ADMIN_ID] = admin_chat()
    path = account.folder / session.STATE_FILE
    state = session.read_private(path)
    state["channel"] = [ADMIN_ID, 1]
    session.write_private(path, state)
    assistant.main()
    assert all((getattr(w, "to_peer", None) or w.peer).channel_id != ADMIN_ID for w in account.writes)


# ── Resultados ────────────────────────────────────────────────────────────────

def test_without_premium_nothing_is_created(account, capsys):
    account.premium = False
    assert assistant.main() == 0
    assert not account.of(channels.CreateChannelRequest) and not account.writes
    for text in (report(account), capsys.readouterr().out):
        assert "no tiene Telegram Premium" in text
    account.premium = True
    assert assistant.main() == 0
    assert "Método recomendado" in report(account)


def test_says_which_method_loses_icons_and_which_shows_sender(account):
    account.change[messages.ForwardMessagesRequest] = {
        "fwd_from": types.MessageFwdHeader(None, from_name=OWNER_NAME)
    }
    assert assistant.main() == 0
    text = report(account)
    assert "Conserva los iconos animados: reenvío sin remitente y copia" in text
    assert "No muestra remitente: copia" in text
    assert "Método recomendado: copia" in text and OWNER_NAME not in text


def test_none_of_the_methods_works(account):
    account.change[messages.ForwardMessagesRequest] = {"entities": None}
    answer = account._answer

    def copy_loses_icons(request):
        if len(account.writes) == 3 and isinstance(request, messages.SendMessageRequest):
            account.change[messages.SendMessageRequest] = {"entities": None}
        return answer(request)

    account._answer = copy_loses_icons
    assert assistant.main() == 0
    assert "Conserva los iconos animados: ninguno" in report(account)
    assert "Método recomendado: ninguno" in report(account)


def test_original_without_icons_proves_nothing(account):
    account.change[messages.SendMessageRequest] = {"entities": None}
    assert assistant.main() == 1
    assert len(account.writes) == 1
    assert "ya llegó sin los iconos" in report(account)


def test_rejected_method_does_not_stop_the_other(account):
    account.fail[messages.ForwardMessagesRequest] = errors.ChatForwardsRestrictedError(None)
    assert assistant.main() == 0
    text = report(account)
    assert "ChatForwardsRestrictedError" in text and "Método recomendado: copia" in text


def test_two_rejections_are_not_a_finished_trial(account, capsys):
    account.fail[messages.ForwardMessagesRequest] = errors.ChatForwardsRestrictedError(None)
    answer = account._answer

    def rejects_the_copy(request):
        if isinstance(request, messages.SendMessageRequest) and len(account.of(messages.SendMessageRequest)) > 1:
            raise errors.ChatWriteForbiddenError(None)
        return answer(request)

    account._answer = rejects_the_copy
    assert assistant.main() == 1
    out, text = capsys.readouterr().out, report(account)
    assert "Ya está" not in out and "ha rechazado las dos formas" in out
    assert "Estado: sin terminar" in text and "ChatWriteForbiddenError" in text


def test_icons_that_are_not_animated_are_not_called_animated(account, capsys):
    account.mime = "image/webp"
    assert assistant.main() == 0
    for text in (report(account), capsys.readouterr().out):
        assert "Conserva los iconos personalizados:" in text and "Conserva los iconos animados" not in text
        assert "solo 0 de los 3 iconos" in text


def test_forgotten_session_asks_only_for_the_qr(account):
    account.login_errors = [errors.AuthKeyNotFound()]
    assert assistant.main() == 0
    assert account.key_requests == 1 and account.logins == 2


def test_forgotten_session_is_not_renewed_forever(account):
    account.login_errors = [errors.AuthKeyNotFound() for _ in range(9)]
    assert assistant.main() == 1
    assert account.logins == 2 and (account.folder / session.KEYS_FILE).exists()


# ── Claves y datos personales ─────────────────────────────────────────────────

@pytest.mark.parametrize("error", [errors.ApiIdInvalidError(None), errors.ApiIdPublishedFloodError(None)])
def test_keys_rejected_by_telegram_are_asked_again(account, error, capsys):
    account.login_errors = [error]
    assert assistant.main() == 0
    assert account.key_requests == 2
    assert "no acepta esas claves" in capsys.readouterr().out


def test_keys_are_not_asked_forever(account):
    account.login_errors = [errors.ApiIdInvalidError(None) for _ in range(50)]
    assert assistant.main() == 1
    assert account.key_requests == assistant.MAX_KEY_ATTEMPTS
    assert not (account.folder / session.KEYS_FILE).exists()


def failures():
    yield lambda a: None
    yield lambda a: setattr(a, "premium", False)
    yield lambda a: setattr(a, "connect_error", OSError(OWNER_PHONE))
    yield lambda a: a.login_errors.append(RuntimeError(f"{OWNER_PHONE} {OWNER_NAME}"))
    yield lambda a: a.login_errors.append(errors.FloodWaitError(None, 9))
    for kind in (channels.CreateChannelRequest, messages.SendMessageRequest, messages.ForwardMessagesRequest,
                 channels.GetMessagesRequest):
        for error in (RuntimeError(f"{OWNER_PHONE} {TEST_ID}"), errors.PeerFloodError(None),
                      errors.RPCError(None, f"{OWNER_NAME}", 400)):
            yield lambda a, k=kind, e=error: a.fail.update({k: e})


@pytest.mark.parametrize("prepare", list(failures()))
def test_nothing_personal_in_the_report_or_on_screen(account, prepare, capsys):
    prepare(account)
    assistant.main()
    shown = "".join(capsys.readouterr())
    for text in (report(account), shown.replace(str(account.folder), "")):
        for personal in (OWNER_NAME, OWNER_PHONE, OWNER_ID, TEST_ID, TEST_ID * 7, API_ID, API_HASH, "usuario_x"):
            assert str(personal) not in text
        assert not re.search(r"\d{5,}|https?:|t\.me|tg:|@|\+34", text.replace(COMMIT, ""))


def test_report_ignores_a_strange_commit(account, monkeypatch):
    monkeypatch.setenv("MENSAJERO_COMMIT", OWNER_PHONE)
    assistant.main()
    assert OWNER_PHONE not in report(account)


def test_cancelling_leaves_everything_ready_to_resume(account, capsys):
    account.login_errors = [KeyboardInterrupt()]
    assert assistant.main() == 1
    assert "doble clic" in capsys.readouterr().out
    assert assistant.main() == 0 and account.key_requests == 1

