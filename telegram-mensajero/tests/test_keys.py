import base64
import subprocess

import pytest

from mensajero import keys
from mensajero.keys import Cleanup
from mensajero.terminal import UserError

API_ID, API_HASH = 12345, "0123456789abcdef0123456789abcdef"
PAGE = f"""App configuration
App api_id:
{API_ID}
App api_hash:
{API_HASH}
App title:
Short name:
FCM credentials
Test configuration:
149.154.167.40:443
DC 2
-----BEGIN RSA PUBLIC KEY-----
MIIBCgKCAQEAyMEdY1aR+sCR3ZSJrtztKTKqigvO/vBfqACJLZtS7QMgCGXJ6XIR
"""


class Clipboard:
    def __init__(self, *contents, result=Cleanup(done=True, cloud=False)):
        self.contents = list(contents)
        self.result = result
        self.cleared = []

    def read(self):
        return self.contents.pop(0)

    def clear(self, text):
        self.cleared.append(text)
        return self.result


def ask(clipboard, pauses=None):
    opened = []
    result = keys.ask_keys(clipboard, opened.append, lambda text: pauses is not None and pauses.append(text))
    assert opened == ["https://my.telegram.org/apps"]
    return result


@pytest.mark.parametrize("text", [
    PAGE, PAGE.replace("\n", "\r\n"), f"api_id: {API_ID} api_hash: {API_HASH}", PAGE.replace("\n", " \t"),
])
def test_whole_page_is_enough(text):
    clipboard = Clipboard(text)
    assert ask(clipboard) == (API_ID, API_HASH)
    assert clipboard.cleared == [text]


def test_values_can_be_copied_one_by_one():
    assert ask(Clipboard(f" {API_ID}\n", API_HASH.upper())) == (API_ID, API_HASH)


def test_says_at_once_what_is_missing(capsys):
    ask(Clipboard("una foto", str(API_ID), "secreto-de-otra-cosa", API_HASH))
    out = capsys.readouterr().out
    assert "api_id y api_hash" in out and "falta api_hash" in out
    assert API_HASH not in out and str(API_ID) not in out and "secreto" not in out


def test_clipboard_with_something_else_is_not_cleared():
    clipboard = Clipboard(*["otra cosa"] * keys.MAX_ATTEMPTS)
    with pytest.raises(UserError, match="doble clic"):
        ask(clipboard)
    assert not clipboard.cleared


@pytest.mark.parametrize("text", ["", "0", "99999999999999", "api_id: 99999999999", "a" * 31, "g" * 32, "0" * 33])
def test_impossible_values_are_not_accepted(text):
    assert keys.extract(text) == (None, None)


def test_says_it_is_clean_only_when_confirmed(capsys):
    pauses = []
    ask(Clipboard(PAGE), pauses)
    assert "borrado lo copiado" in capsys.readouterr().out and len(pauses) == 1


@pytest.mark.parametrize("contents", [[PAGE], [str(API_ID), API_HASH]])
@pytest.mark.parametrize("result, cloud", [
    (Cleanup(done=False, cloud=False), False),
    (Cleanup(done=False, cloud=True), True),
    (Cleanup(done=False, cloud=None), True),
    (Cleanup(done=True, cloud=True), True),
])
def test_owner_is_told_how_to_delete_what_could_not_be_confirmed(capsys, contents, result, cloud):
    pauses = []
    assert ask(Clipboard(*contents, result=result), pauses) == (API_ID, API_HASH)
    out = capsys.readouterr().out
    assert out.count("Windows + V") == 1 and ("nube" in out) is cloud
    assert "borrado lo copiado" not in out
    # Espera a que lo lea: después, el código QR limpia la pantalla.
    assert len(pauses) == len(contents) + 1


@pytest.mark.parametrize("output, expected", [
    ("borrado no", Cleanup(True, False)), ("borrado si", Cleanup(True, True)),
    ("borrado desconocida", Cleanup(True, None)),
    ("fallo no", Cleanup(False, False)), ("fallo desconocida", Cleanup(False, None)),
    ("", Cleanup(False, None)), ("Excepción", Cleanup(False, None)),
    (subprocess.TimeoutExpired("x", 1), Cleanup(False, None)), (OSError(), Cleanup(False, None)),
])
def test_cleaning_is_confirmed_only_by_its_own_answer(monkeypatch, output, expected):
    seen = {}

    def run(command, **options):
        seen.update(options, command=[str(part) for part in command])
        if isinstance(output, Exception):
            raise output
        return subprocess.CompletedProcess(command, 0, stdout=f"{output}\n")

    monkeypatch.setenv("SystemRoot", "C:/Windows")
    monkeypatch.setattr(keys.subprocess, "run", run)
    assert keys.WindowsClipboard().clear(PAGE) == expected
    assert API_HASH not in " ".join(seen["command"])
    assert base64.b64decode(seen["input"]).decode() == PAGE


def test_clipboard_text_arrives_unchanged(monkeypatch):
    text = "ñ €\r\n" + PAGE
    encoded = base64.b64encode(text.encode()).decode()
    monkeypatch.setenv("SystemRoot", "C:/Windows")
    monkeypatch.setattr(keys.subprocess, "run", lambda c, **_: subprocess.CompletedProcess(c, 0, stdout=encoded + "\n"))
    assert keys.WindowsClipboard().read() == text
