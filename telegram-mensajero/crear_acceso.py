"""Crea en el Escritorio el acceso directo, fijado a un commit ya revisado.

    py -I crear_acceso.py <commit completo>

No se guarda en Z:, donde otros podrían cambiarlo y ejecutar lo que quisieran con la sesión del dueño."""

import argparse
import os
import re
import sys
from pathlib import Path

REPO = "https://github.com/Zambudio/buenchollo-app.git"
NAME = "Autorizar mensajero de Telegram.cmd"
TEMP_NAME = "buenchollo-mensajero"
TEMPLATE = Path(__file__).resolve().parent / "acceso.cmd.plantilla"


def desktop() -> Path:
    import winreg

    key = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as handle:
        return Path(os.path.expandvars(winreg.QueryValueEx(handle, "Desktop")[0]))


def create(commit: str, folder: Path, repo: str = REPO) -> Path:
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        sys.exit("Hace falta el commit completo: 40 letras y números.")
    content = TEMPLATE.read_text(encoding="ascii")
    for name, value in (("COMMIT", commit), ("REPO", repo), ("TEMP_NAME", TEMP_NAME)):
        content = content.replace(f"__{name}__", value)
    path = folder / NAME
    path.write_bytes(content.replace("\n", "\r\n").encode("ascii"))
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Crea el acceso directo del mensajero")
    parser.add_argument("commit")
    parser.add_argument("--carpeta", type=Path, help="por defecto, el Escritorio")
    options = parser.parse_args()
    print(create(options.commit, options.carpeta or desktop()))
