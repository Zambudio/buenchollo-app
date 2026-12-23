"""Carpeta privada del usuario (sesión, claves, progreso e informe) y cliente de Telegram."""

import contextlib
import csv
import json
import logging
import os
import subprocess
from pathlib import Path
from typing import Any

from telethon import TelegramClient

from mensajero import network
from mensajero.terminal import UserError

DEFAULT_SESSION = Path.home() / ".buenchollo-mensajero" / "mensajero.session"
KEYS_FILE, STATE_FILE, REPORT_FILE = OWN_FILES = ("claves.json", "estado.json", "informe.txt")


def session_path() -> Path:
    raw = os.environ.get("MENSAJERO_SESION", "").strip()
    path = (Path(raw).expanduser() if raw else DEFAULT_SESSION).resolve()
    if path.suffix != ".session":
        raise UserError("MENSAJERO_SESION tiene que terminar en .session.")
    if any((parent / ".git").exists() for parent in path.parents):
        raise UserError("La sesión no puede guardarse dentro de un repositorio. Cambia MENSAJERO_SESION.")
    return path


def protect_folder(path: Path) -> None:
    """Deja la carpeta de la sesión accesible solo para el usuario actual, antes
    de que exista el archivo. Exige una carpeta dedicada: cambiar los permisos de
    una compartida con otras cosas las dejaría inaccesibles."""
    folder = path.parent
    folder.mkdir(parents=True, exist_ok=True)
    items = list(folder.iterdir())
    if any(not item.name.startswith((path.name, *OWN_FILES)) for item in items):
        raise UserError("La carpeta de la sesión contiene otros archivos. Usa una carpeta solo para ella.")
    try:
        if os.name == "nt":
            _restrict_windows(folder, items)
        else:
            folder.chmod(0o700)
            for item in items:
                item.chmod(0o600)
    except (OSError, subprocess.SubprocessError):
        raise UserError("No se han podido restringir los permisos de la carpeta de la sesión.") from None


def _restrict_windows(folder: Path, items: list[Path]) -> None:
    system = Path(os.environ["SystemRoot"]) / "System32"
    who = subprocess.run(
        [system / "whoami.exe", "/user", "/fo", "csv", "/nh"], capture_output=True, text=True, check=True, timeout=30
    )
    sid = next(csv.reader([who.stdout.strip()]))[1]

    def icacls(*args: str | Path) -> None:
        subprocess.run([system / "icacls.exe", *args], capture_output=True, check=True, timeout=30)

    # `/inheritance:r` solo quita lo heredado: `/reset` borra antes los permisos
    # dados a mano a otros usuarios, también en los archivos.
    icacls(folder, "/reset")
    for item in items:
        icacls(item, "/reset")
    icacls(folder, "/inheritance:r", "/grant:r", f"*{sid}:(OI)(CI)F")


def write_private(path: Path, data: dict[str, Any] | str) -> None:
    """Escritura completa o ninguna: cerrar la ventana a medias no estropea lo guardado."""
    text = data if isinstance(data, str) else json.dumps(data)
    temporary = path.with_name(f"{path.name}.tmp")
    temporary.touch(mode=0o600)
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)


def read_private(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def build_client(path: Path, api_id: int, api_hash: str, *, login: bool) -> TelegramClient:
    # Ni los avisos de Telethon ni las trazas de asyncio salen por pantalla.
    silent = logging.getLogger("mensajero.telethon")
    for logger in (silent, logging.getLogger("asyncio")):
        logger.addHandler(logging.NullHandler())
        logger.propagate = False
    client = TelegramClient(
        str(path),
        api_id,
        api_hash,
        # Sin reintentos propios: un envío dudoso no se repite y las esperas las decide quien llama.
        request_retries=0,
        flood_sleep_threshold=0,
        auto_reconnect=False,
        raise_last_call_error=True,
        # Solo al iniciar sesión, para saber cuándo se escanea el QR. Después,
        # Telegram no nos manda los mensajes nuevos de los demás chats.
        receive_updates=login,
        # Nombre con el que aparece en Ajustes > Dispositivos.
        device_model="BuenCholloTech mensajero",
        base_logger=silent,
    )
    # Sin copia local de nombres, usuarios ni teléfonos.
    client.session.save_entities = False
    return client


async def close_client(client: Any) -> None:
    """Nunca falla: lo que importa ya ha pasado. La sesión se cierra siempre, para poder apartarla."""
    with contextlib.suppress(Exception):
        await network.limited(client.disconnect(), network.CLOSE_SECONDS)
    with contextlib.suppress(Exception):
        client.session.close()


def set_aside(path: Path) -> None:
    """Conserva una sesión que Telegram ya no reconoce: a veces es temporal."""
    os.replace(path, path.with_name(f"{path.name}.invalida"))
