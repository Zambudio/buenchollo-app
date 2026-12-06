"""Quitafondos: servidor rembg local (contenedor `buenchollo-rembg` en el NAS)."""

from __future__ import annotations

import requests

# isnet-general-use: buen recorte de productos y licencia apta para uso comercial
# (el modelo por defecto del servidor, bria-rmbg, es CC BY-NC).
DEFAULT_MODEL = "isnet-general-use"


class RembgClient:
    def __init__(self, base_url: str, model: str = DEFAULT_MODEL, timeout: float = 180.0) -> None:
        self._url = base_url.rstrip("/") + "/api/remove"
        self._model = model
        self._timeout = timeout

    def remove(self, image: bytes) -> bytes:
        resp = requests.post(
            self._url,
            files={"file": ("image", image, "application/octet-stream")},
            data={"model": self._model},
            timeout=self._timeout,
        )
        resp.raise_for_status()
        if not resp.content.startswith(b"\x89PNG"):
            raise ValueError("rembg no devolvió un PNG")
        return resp.content
