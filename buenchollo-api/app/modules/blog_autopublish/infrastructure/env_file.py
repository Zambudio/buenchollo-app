"""Guardar variables en un `.env` existente sin tocar el resto ni mostrarlas
(lo usa `authorize-drive --write-env` para las credenciales de Google Drive)."""

from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path

_ASSIGNMENT = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=")


def upsert_env(text: str, values: dict[str, str]) -> str:
    """Sustituye las líneas `CLAVE=…` de esas claves (todas, si se repiten) y
    añade al final las que no están. Comentarios y demás líneas, intactos."""
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines()
    found: set[str] = set()
    for i, line in enumerate(lines):
        match = _ASSIGNMENT.match(line)
        if match and match.group(1) in values:
            key = match.group(1)
            lines[i] = f"{key}={values[key]}"
            found.add(key)
    missing = [f"{key}={value}" for key, value in values.items() if key not in found]
    if missing and lines and lines[-1].strip():
        lines.append("")
    return newline.join(lines + missing) + newline


def write_env(path: Path, values: dict[str, str]) -> None:
    """Escritura atómica (fichero temporal en la misma carpeta y `os.replace`)."""
    if not path.is_file():
        raise FileNotFoundError(f"No existe el fichero .env: {path}")
    updated = upsert_env(path.read_text(encoding="utf-8"), values)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".env.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(updated)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
