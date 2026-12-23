import asyncio
import os
import stat
import subprocess

import pytest

from mensajero import session, terminal
from mensajero.terminal import UserError, ask_hidden

API_ID, API_HASH = 12345, "0123456789abcdef0123456789abcdef"


def test_refuses_to_ask_when_typing_would_be_visible(monkeypatch):
    monkeypatch.setattr(terminal.sys.stdin, "isatty", lambda: False, raising=False)
    with pytest.raises(UserError, match="doble clic"):
        ask_hidden("Contraseña")


def test_spaces_of_the_password_are_kept(monkeypatch):
    monkeypatch.setattr(terminal, "require_console", lambda: None)
    monkeypatch.setattr(terminal.getpass, "getpass", lambda _: " clave con espacios ")
    assert ask_hidden("Contraseña") == " clave con espacios "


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


def test_only_the_user_can_open_the_folder(tmp_path):
    path = tmp_path / "privada" / "mensajero.session"
    session.protect_folder(path)
    path.write_text("x")
    session.write_private(path.parent / session.KEYS_FILE, {"a": 1})
    session.protect_folder(path)
    for file in (path, path.parent / session.KEYS_FILE):
        if os.name == "nt":
            acl = subprocess.run(["icacls", str(file)], capture_output=True, text=True, check=True).stdout
            assert acl.count(":(") == 1 and "(F)" in acl
        else:
            assert stat.S_IMODE(file.stat().st_mode) == 0o600
    assert path.read_text() == "x"


def test_stops_if_permissions_fail(monkeypatch, tmp_path):
    def broken(*args, **kwargs):
        raise OSError

    monkeypatch.setattr(session, "_restrict_windows", broken)
    monkeypatch.setattr(session.Path, "chmod", broken)
    with pytest.raises(UserError, match="permisos"):
        session.protect_folder(tmp_path / "privada" / "mensajero.session")


@pytest.mark.skipif(os.name != "nt", reason="permisos de Windows")
def test_permissions_of_other_users_are_removed(tmp_path):
    folder = tmp_path / "previa"
    folder.mkdir()
    path = folder / "mensajero.session"
    items = [folder, path, *(folder / name for name in session.OWN_FILES)]
    for item in items[1:]:
        item.write_text("x")
    for item in items:
        subprocess.run(["icacls", str(item), "/grant", "*S-1-1-0:R"], capture_output=True, check=True)
    session.protect_folder(path)
    for item in items:
        acl = subprocess.run(["icacls", str(item)], capture_output=True, text=True, check=True).stdout
        assert acl.count(":(") == 1 and "(F)" in acl


def test_private_file_survives_a_failed_write(tmp_path):
    path = tmp_path / session.STATE_FILE
    session.write_private(path, {"a": 1})
    with pytest.raises(TypeError):
        session.write_private(path, {"a": object()})
    assert session.read_private(path) == {"a": 1}


@pytest.mark.parametrize("content", ["", "{", "[]", "\x00\x00"])
def test_damaged_file_counts_as_missing(tmp_path, content):
    path = tmp_path / session.STATE_FILE
    path.write_text(content)
    assert session.read_private(path) == {}


@pytest.mark.parametrize("login", [False, True])
def test_client_never_retries_and_only_listens_while_logging_in(tmp_path, login):
    async def go():
        client = session.build_client(tmp_path / "a.session", API_ID, API_HASH, login=login)
        try:
            return (client._request_retries, client.flood_sleep_threshold, client._auto_reconnect,
                    client._no_updates, client.session.save_entities)
        finally:
            await client.disconnect()

    assert asyncio.run(go()) == (0, 0, False, not login, False)
