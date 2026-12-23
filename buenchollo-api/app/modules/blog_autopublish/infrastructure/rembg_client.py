"""Quitafondos: contenedor `buenchollo-rembg` del NAS (`scripts/rembg_server.py`)."""

from __future__ import annotations

import io

import requests
from PIL import Image

from app.modules.blog_autopublish.domain.ports import CutoutUnavailableError


class RembgClient:
    def __init__(self, base_url: str, timeout: float = 180.0) -> None:
        self._url = base_url.rstrip("/") + "/mask"
        self._timeout = timeout

    def mask(self, image: bytes, model: str) -> bytes:
        # La foto llega ya abierta y convertida a PNG: si esto falla, es el servicio.
        try:
            resp = requests.post(self._url, params={"model": model}, data=image, timeout=self._timeout)
        except requests.RequestException as exc:
            raise CutoutUnavailableError(f"{model}: sin respuesta ({type(exc).__name__})") from exc
        if resp.status_code != 200:
            raise CutoutUnavailableError(f"{model}: HTTP {resp.status_code} {resp.text[:150]}".strip())
        try:
            Image.open(io.BytesIO(resp.content), formats=["PNG"]).load()
        except Exception as exc:
            raise CutoutUnavailableError(f"{model}: la respuesta no es una máscara válida") from exc
        return resp.content
