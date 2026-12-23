"""Cortes de red con el cliente real de Telethon: qué ve el dueño y qué queda anotado."""

import asyncio
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from mensajero import network, session

OFFLINE = "No hay conexión con Telegram"


def cut(folder, place, failure):
    done = subprocess.run(
        [sys.executable, "-m", "tests.corte", place, failure], capture_output=True, encoding="utf-8", timeout=60,
        cwd=Path(__file__).parent.parent, stdin=subprocess.DEVNULL,
        env={**os.environ, "PYTHONIOENCODING": "utf-8", "MENSAJERO_SESION": str(folder / "p" / "mensajero.session")},
    )
    report = (folder / "p" / session.REPORT_FILE).read_text(encoding="utf-8")
    assert "Traceback" not in done.stdout + done.stderr and not done.stderr, done.stderr
    assert int(re.search(r"código 1, (\d+) s", done.stdout)[1]) <= 12, done.stdout
    return done.stdout, report


@pytest.mark.parametrize("place, failure", [
    ("sin sesión", "calla"), ("sin sesión", "cierra"),
    ("con sesión", "calla"), ("con sesión", "cierra"), ("con sesión", "429"),
    ("consulta", "calla"), ("consulta", "cierra"), ("consulta", "cancela"),
])
def test_any_network_cut_is_explained(tmp_path, place, failure):
    out, report = cut(tmp_path, place, failure)
    assert OFFLINE in out and OFFLINE in report
    assert "Se quedó en: inicio de sesión" in report


@pytest.mark.parametrize("failure", ["calla", "cierra", "cancela"])
def test_doubtful_channel_creation_is_remembered(tmp_path, failure):
    out, report = cut(tmp_path, "canal", failure)
    assert "No se sabe si Telegram ha creado el canal" in out and "No se sabe" in report
    assert session.read_private(tmp_path / "p" / session.STATE_FILE)["creating"] is True


@pytest.mark.parametrize("place", ["consulta", "canal"])
def test_ctrl_c_is_not_a_network_failure(tmp_path, place):
    out, report = cut(tmp_path, place, "ctrl-c")
    assert "Cancelado" in out and "Cancelado" in report and OFFLINE not in out


def test_forgotten_session_is_set_aside_and_the_qr_is_asked_again(tmp_path):
    out, report = cut(tmp_path, "con sesión", "404")
    folder = tmp_path / "p"
    assert "ya no reconoce la sesión" in out
    assert (folder / "mensajero.session.invalida").exists() and (folder / session.KEYS_FILE).exists()


def test_a_result_of_its_own_is_not_mistaken_for_a_limit():
    async def expired_qr():
        raise asyncio.TimeoutError

    async def go():
        with pytest.raises(asyncio.TimeoutError):
            await network.limited(expired_qr(), 5)
        with pytest.raises(ConnectionError):
            await network.limited(asyncio.sleep(5), 0.01)

    asyncio.run(go())
