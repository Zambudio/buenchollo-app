"""Archivo de sesión (da acceso a la cuenta) y cliente de Telegram."""

import csv
import logging
import os
import subprocess
from pathlib import Path

from telethon import TelegramClient

from mensajero.terminal import UserError, env_or_ask

DEFAULT_SESSION = Path.home() / ".buenchollo-mensajero" / "mensajero.session"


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
    if any(not item.name.startswith(path.name) for item in folder.iterdir()):
        raise UserError("La carpeta de la sesión contiene otros archivos. Usa una carpeta solo para ella.")
    try:
        if os.name == "nt":
            _restrict_windows(folder, path)
        else:
            folder.chmod(0o700)
            if path.exists():
                path.chmod(0o600)
    except (OSError, subprocess.SubprocessError):
        raise UserError("No se han podido restringir los permisos de la carpeta de la sesión.") from None


def _restrict_windows(folder: Path, path: Path) -> None:
    system = Path(os.environ["SystemRoot"]) / "System32"
    who = subprocess.run(
        [system / "whoami.exe", "/user", "/fo", "csv", "/nh"], capture_output=True, text=True, check=True, timeout=30
    )
    sid = next(csv.reader([who.stdout.strip()]))[1]

    def icacls(*args: str | Path) -> None:
        subprocess.run([system / "icacls.exe", *args], capture_output=True, check=True, timeout=30)

    # `/inheritance:r` solo quita lo heredado: `/reset` borra antes los permisos
    # dados a mano a otros usuarios, también en el archivo.
    icacls(folder, "/reset")
    if path.exists():
        icacls(path, "/reset")
    icacls(folder, "/inheritance:r", "/grant:r", f"*{sid}:(OI)(CI)F")


def build_client(path: Path) -> TelegramClient:
    api_id = env_or_ask("TELEGRAM_API_ID", "api_id")
    if not api_id.isdecimal():
        raise UserError("El api_id tiene que ser un número.")
    api_hash = env_or_ask("TELEGRAM_API_HASH", "api_hash")
    # Los avisos de Telethon no salen por pantalla.
    silent = logging.getLogger("mensajero.telethon")
    silent.addHandler(logging.NullHandler())
    silent.propagate = False
    client = TelegramClient(
        str(path),
        int(api_id),
        api_hash,
        # Sin reintentos propios: un envío dudoso no se repite y las esperas las decide quien llama.
        request_retries=0,
        flood_sleep_threshold=0,
        auto_reconnect=False,
        raise_last_call_error=True,
        # Telegram no nos manda los mensajes nuevos de los demás chats.
        receive_updates=False,
        # Nombre con el que aparece en Ajustes > Dispositivos.
        device_model="BuenCholloTech mensajero",
        base_logger=silent,
    )
    # Sin copia local de nombres, usuarios ni teléfonos.
    client.session.save_entities = False
    return client
