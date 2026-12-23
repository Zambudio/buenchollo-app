import pytest

from mensajero import keys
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
    def __init__(self, *contents):
        self.contents = list(contents)
        self.cleared = 0

    def read(self):
        return self.contents.pop(0)

    def clear(self):
        self.cleared += 1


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
    assert clipboard.cleared == 1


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
    assert clipboard.cleared == 0


@pytest.mark.parametrize("text", ["", "0", "99999999999999", "api_id: 99999999999", "a" * 31, "g" * 32, "0" * 33])
def test_impossible_values_are_not_accepted(text):
    assert keys.extract(text) == (None, None)
