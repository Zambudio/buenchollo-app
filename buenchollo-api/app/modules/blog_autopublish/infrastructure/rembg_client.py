"""Quitafondos: servidor rembg local (contenedor `buenchollo-rembg` en el NAS)."""

from __future__ import annotations

import requests


class RembgClient:
    def __init__(self, base_url: str, timeout: float = 180.0) -> None:
        self._url = base_url.rstrip("/") + "/api/remove"
        self._timeout = timeout

    def mask(self, image: bytes, model: str) -> bytes:
        resp = requests.post(
            self._url,
            files={"file": ("image", image, "application/octet-stream")},
            data={"model": model, "om": "true"},
            timeout=self._timeout,
        )
        resp.raise_for_status()
        if not resp.content.startswith(b"\x89PNG"):
            raise ValueError("rembg no devolvió un PNG")
        return resp.content
