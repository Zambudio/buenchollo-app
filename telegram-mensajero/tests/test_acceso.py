"""El archivo de doble clic: ejecuta una copia temporal del commit fijado."""

import base64
import os
import shutil
import subprocess
import sys
import time

import pytest

import crear_acceso

COMMIT = "a" * 40
windows = pytest.mark.skipif(os.name != "nt", reason="archivo .cmd")


def test_file_is_pinned_to_the_commit(tmp_path):
    path = crear_acceso.create(COMMIT, tmp_path)
    content = path.read_bytes()
    assert COMMIT.encode() in content and b"__" not in content
    assert content.count(b"\n") == content.count(b"\r\n") and content.isascii()


@pytest.mark.parametrize("commit", ["", "main", "a" * 39, "A" * 40, "a" * 40 + "&calc", "g" * 40])
def test_only_a_full_commit_is_accepted(tmp_path, commit):
    with pytest.raises(SystemExit):
        crear_acceso.create(commit, tmp_path)
    assert not list(tmp_path.iterdir())


def git(repo, *args):
    return subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=x", "-c", "user.email=x@example.com", *args],
        capture_output=True, text=True, check=True,
    ).stdout.strip()


FAKE_TOOL = """
import os, pathlib, sys
out = pathlib.Path(os.environ["SALIDA"])
out.write_text("%s|" + os.environ["MENSAJERO_COMMIT"] + "|" + str(pathlib.Path(__file__).parent)
    + "|" + os.environ.get("PYTHONPATH", ""), encoding="utf-8")
sys.exit(int(os.environ.get("CODIGO", "0")))
"""


@pytest.fixture
def published(tmp_path):
    """Repositorio con el commit revisado y otro posterior sin revisar."""
    repo = tmp_path / "repo"
    tool = repo / "telegram-mensajero"
    tool.mkdir(parents=True)
    git(repo, "init", "-q")
    for name in ("requirements.txt", "requirements-build.txt"):
        (tool / name).write_text("")
    commits = []
    for version in ("revisado", "posterior"):
        (tool / "iniciar.py").write_text(FAKE_TOOL % version)
        git(repo, "add", ".")
        git(repo, "commit", "-qm", version)
        commits.append(git(repo, "rev-parse", "HEAD"))
    return repo, commits[0]


def launch(tmp_path, repo, commit, **env):
    temp = tmp_path / "con espacio & más"
    temp.mkdir(exist_ok=True)
    file = crear_acceso.create(commit, tmp_path, str(repo))
    done = subprocess.run(
        ["cmd.exe", "/d", "/c", str(file)], stdin=subprocess.DEVNULL, capture_output=True, timeout=120, cwd=tmp_path,
        env={**os.environ, "TEMP": str(temp), "TMP": str(temp), "SALIDA": str(tmp_path / "salida.txt"), **env},
    )
    return done.returncode, (done.stdout + done.stderr).decode("cp850"), temp


@windows
@pytest.mark.parametrize("code", [0, 1])
def test_runs_the_reviewed_commit_and_deletes_the_copy(tmp_path, published, code):
    repo, commit = published
    returncode, out, temp = launch(tmp_path, repo, commit, CODIGO=str(code))
    version, seen, where, _ = (tmp_path / "salida.txt").read_text(encoding="utf-8").split("|")
    assert (version, seen) == ("revisado", commit), out
    assert where.startswith(str(temp)) and returncode == code
    assert not list(temp.iterdir())


@windows
def test_leftovers_from_a_closed_window_are_not_run(tmp_path, published):
    repo, commit = published
    old = tmp_path / "con espacio & más" / crear_acceso.TEMP_NAME / "codigo" / "telegram-mensajero"
    old.mkdir(parents=True)
    (old / "iniciar.py").write_text("raise SystemExit(9)")
    returncode, out, temp = launch(tmp_path, repo, commit)
    assert returncode == 0, out
    assert not list(temp.iterdir())


@windows
def test_unknown_commit_runs_nothing(tmp_path, published):
    repo, _ = published
    returncode, out, temp = launch(tmp_path, repo, "b" * 40)
    assert returncode == 1 and "No se ha podido descargar" in out
    assert not (tmp_path / "salida.txt").exists() and not (temp / crear_acceso.TEMP_NAME).exists()


@windows
def test_second_window_does_not_touch_the_first(tmp_path, published):
    repo, commit = published
    temp = tmp_path / "con espacio & más"
    copy = temp / crear_acceso.TEMP_NAME
    copy.mkdir(parents=True)
    (copy / "en-uso.txt").touch()
    lock = temp / f"{crear_acceso.TEMP_NAME}.lock"
    holder = subprocess.Popen(
        f'cmd.exe /d /c "9>"{lock}" {sys.executable} -c "input()""', stdin=subprocess.PIPE,
    )
    try:
        while not lock.exists():
            pass
        returncode, out, _ = launch(tmp_path, repo, commit)
    finally:
        holder.communicate(b"\n")
    assert returncode == 1 and "Ya esta abierta" in out
    assert (copy / "en-uso.txt").exists()


@windows
def test_user_configuration_runs_nothing(tmp_path, published):
    repo, commit = published
    home = tmp_path / "casa"
    hooks = home / "ganchos"
    hooks.mkdir(parents=True)
    for hook in ("post-checkout", "reference-transaction"):
        (hooks / hook).write_text(f"#!/bin/sh\ntouch '{(tmp_path / 'gancho').as_posix()}'\n", newline="\n")
    (home / ".gitconfig").write_text(f"[core]\n\thooksPath = {hooks.as_posix()}\n")
    returncode, out, _ = launch(
        tmp_path, repo, commit, HOME=str(home), USERPROFILE=str(home), PYTHONPATH=str(tmp_path / "otro")
    )
    assert returncode == 0, out
    assert not (tmp_path / "gancho").exists()
    assert (tmp_path / "salida.txt").read_text(encoding="utf-8").endswith("|")


SYSTEM = os.path.join(os.environ.get("SystemRoot", ""), "System32")


@windows
@pytest.mark.parametrize("path, expected", [
    ([SYSTEM], "Falta Git"), ([SYSTEM, os.path.dirname(shutil.which("git") or "")], "Falta Python"),
])
def test_says_what_is_missing(tmp_path, published, path, expected):
    repo, commit = published
    returncode, out, _ = launch(tmp_path, repo, commit, PATH=os.pathsep.join(path))
    assert returncode == 1 and expected in out and "internet" not in out


@windows
def test_says_when_the_old_copy_is_in_use(tmp_path, published):
    repo, commit = published
    old = tmp_path / "con espacio & más" / crear_acceso.TEMP_NAME
    old.mkdir(parents=True)
    with open(old / "en-uso.txt", "w"):
        returncode, out, _ = launch(tmp_path, repo, commit)
    assert returncode == 1 and "copia anterior" in out and "internet" not in out
    assert not (tmp_path / "salida.txt").exists()


POWERSHELL = ["powershell.exe", "-NoProfile", "-Command"]
HISTORY = """
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$c = [Windows.ApplicationModel.DataTransfer.Clipboard, Windows.ApplicationModel.DataTransfer, ContentType=WindowsRuntime]
$m = [System.WindowsRuntimeSystemExtensions].GetMethods() | ? { $_.Name -eq 'AsTask' -and
  $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | select -First 1
function Wait-Op($o, [type]$t) { $m.MakeGenericMethod($t).Invoke($null, @($o)).Result }
"activo=$($c::IsHistoryEnabled())"
$r = Wait-Op ($c::GetHistoryItemsAsync()) ([Windows.ApplicationModel.DataTransfer.ClipboardHistoryItemsResult])
"estado=$($r.Status)"
foreach ($i in $r.Items) { "[" + (Wait-Op ($i.Content.GetTextAsync()) ([string])) + "]" }
"""


def history():
    return subprocess.run([*POWERSHELL, HISTORY], capture_output=True, text=True, timeout=60).stdout


@windows
@pytest.mark.skipif("CI" not in os.environ, reason="usa el portapapeles real")
def test_real_clipboard_forgets_only_what_was_copied():
    from mensajero.keys import WindowsClipboard

    key = r"HKCU\Software\Microsoft\Clipboard"
    subprocess.run(["reg", "add", key, "/v", "EnableClipboardHistory", "/t", "REG_DWORD", "/d", "1", "/f"], check=True)
    clipboard = WindowsClipboard()
    page = "App api_id:\r\n12345\r\nApp api_hash:\r\n0123456789abcdef0123456789abcdef\r\nñ €"
    for text in ("otra cosa del usuario", page):
        encoded = base64.b64encode(text.encode()).decode()
        subprocess.run([*POWERSHELL, "Set-Clipboard ([Text.Encoding]::UTF8.GetString("
                        f"[Convert]::FromBase64String('{encoded}')))"], check=True)
        time.sleep(1)
    before = history()
    assert "otra cosa del usuario" in before and "0123456789abcdef" in before, before
    assert clipboard.read() == page
    assert clipboard.clear(page).done
    assert clipboard.read() == ""
    after = history()
    assert "otra cosa del usuario" in after and "0123456789abcdef" not in after, after
