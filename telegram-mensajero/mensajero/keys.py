"""Claves de aplicación (api_id y api_hash). Telegram solo las da en
my.telegram.org, a cada persona con su teléfono: ese paso no se puede automatizar."""

import base64
import os
import re
import subprocess
import webbrowser
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from mensajero.terminal import UserError

PAGE = "https://my.telegram.org/apps"
MAX_ATTEMPTS = 15
MAX_API_ID = 2**31 - 1

_ID = re.compile(r"api_id\W*(\d+)\b", re.IGNORECASE)
_HASH = re.compile(r"api_hash\W*([0-9a-f]{32})\b", re.IGNORECASE)


@dataclass(frozen=True)
class Cleanup:
    """`done`: comprobado que ya no está. `cloud`: si puede haberse copiado a la nube (None: no se sabe)."""

    done: bool
    cloud: bool | None


class Clipboard(Protocol):
    def read(self) -> str: ...
    def clear(self, text: str) -> Cleanup: ...


class WindowsClipboard:
    def read(self) -> str:
        try:
            return base64.b64decode(self._run("leer")).decode("utf-8")
        except ValueError:
            return ""

    def clear(self, text: str) -> Cleanup:
        """Borra solo ese texto, también del historial (Windows + V)."""
        answer = self._run("borrar", base64.b64encode(text.encode()).decode()).split()
        result, cloud = answer if len(answer) == 2 else ("fallo", "desconocida")
        return Cleanup(done=result == "borrado", cloud={"si": True, "no": False}.get(cloud))

    @staticmethod
    def _run(action: str, data: str = "") -> str:
        shell = Path(os.environ["SystemRoot"]) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
        script = Path(__file__).with_name("portapapeles.ps1")
        try:
            return subprocess.run(
                [shell, "-NoProfile", "-NonInteractive", "-STA", "-ExecutionPolicy", "Bypass", "-File", script, action],
                input=data, capture_output=True, encoding="ascii", errors="replace", timeout=60, check=False,
            ).stdout
        except (OSError, subprocess.SubprocessError):
            return ""


def extract(text: str) -> tuple[int | None, str | None]:
    """De la página entera copiada o de un valor suelto."""
    text = text.strip()
    raw_id = _ID.search(text)
    number = raw_id[1] if raw_id else text if re.fullmatch(r"[0-9]{1,10}", text) else "0"
    raw_hash = _HASH.search(text)
    api_hash = raw_hash[1] if raw_hash else text if re.fullmatch(r"[0-9a-fA-F]{32}", text) else None
    api_id = int(number) if len(number) <= 10 else 0
    return (api_id if 0 < api_id <= MAX_API_ID else None), (api_hash.lower() if api_hash else None)


def ask_keys(
    clipboard: Clipboard | None = None, open_page: Callable[[str], object] = webbrowser.open,
    pause: Callable[[str], object] = input,
) -> tuple[int, str]:
    clipboard = clipboard or WindowsClipboard()
    print("Se abre la página de Telegram. Entra con tu teléfono y, si te pide crear una aplicación,")
    print("escribe «mensajero» en los dos primeros campos y pulsa Create application.")
    print("Cuando veas api_id y api_hash, copia toda la página (Ctrl+A y Ctrl+C) y vuelve aquí.\n")
    open_page(PAGE)
    api_id = api_hash = None
    cleanups = []
    for _ in range(MAX_ATTEMPTS):
        pause("Pulsa Intro cuando la hayas copiado: ")
        text = clipboard.read()
        new_id, new_hash = extract(text)
        if new_id or new_hash:
            cleanups.append(clipboard.clear(text))
        api_id, api_hash = new_id or api_id, new_hash or api_hash
        if api_id and api_hash:
            _report_cleanup(cleanups, pause)
            return api_id, api_hash
        missing = " y ".join(name for name, value in (("api_id", api_id), ("api_hash", api_hash)) if not value)
        print(f"En lo copiado falta {missing}. Copia otra vez la página donde aparecen.")
    raise UserError("No se han encontrado las claves. Vuelve a hacer doble clic cuando las tengas a la vista.")


def _report_cleanup(cleanups: list[Cleanup], pause: Callable[[str], object]) -> None:
    done = all(c.done for c in cleanups)
    in_cloud = any(c.cloud is not False for c in cleanups)
    if done and not in_cloud:
        print("Claves recibidas, y borrado lo copiado del portapapeles y de su historial.")
        return
    problem = (
        "lo he borrado de este PC, pero puede quedar una copia" if done
        else "no he podido confirmar que lo copiado se haya borrado"
    )
    where = " en la nube de Windows y en tus otros dispositivos" if in_cloud else ""
    if in_cloud and not done:
        where = " (puede estar también en la nube de Windows y en tus otros dispositivos)"
    print(f"Claves recibidas, pero {problem}{where}: pulsa Windows + V y elimina ese elemento si aparece.")
    # Después, el código QR limpia la pantalla.
    pause("Pulsa Intro para seguir: ")
