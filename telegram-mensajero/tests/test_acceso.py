"""El archivo de doble clic: ejecuta una copia temporal del commit fijado."""

import os
import subprocess
import sys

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
out.write_text("%s|" + os.environ["MENSAJERO_COMMIT"] + "|" + str(pathlib.Path(__file__).parent))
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
    version, seen, where = (tmp_path / "salida.txt").read_text().split("|")
    assert (version, seen) == ("revisado", commit), out
    assert where.startswith(str(temp)) and returncode == code
    assert not (temp / crear_acceso.TEMP_NAME).exists()


@windows
def test_leftovers_from_a_closed_window_are_not_run(tmp_path, published):
    repo, commit = published
    old = tmp_path / "con espacio & más" / crear_acceso.TEMP_NAME / "codigo" / "telegram-mensajero"
    old.mkdir(parents=True)
    (old / "iniciar.py").write_text("raise SystemExit(9)")
    returncode, out, temp = launch(tmp_path, repo, commit)
    assert returncode == 0, out
    assert not (temp / crear_acceso.TEMP_NAME).exists()


@windows
def test_unknown_commit_runs_nothing(tmp_path, published):
    repo, _ = published
    returncode, out, temp = launch(tmp_path, repo, "b" * 40)
    assert returncode == 1 and "No se ha podido preparar" in out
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
@pytest.mark.skipif("CI" not in os.environ, reason="usa el portapapeles real")
def test_real_clipboard_is_read_and_cleared():
    from mensajero.keys import WindowsClipboard

    subprocess.run(["powershell.exe", "-NoProfile", "-Command", "Set-Clipboard 'api_id: 12345'"], check=True)
    clipboard = WindowsClipboard()
    assert clipboard.read().strip() == "api_id: 12345"
    clipboard.clear()
    assert not clipboard.read().strip()
