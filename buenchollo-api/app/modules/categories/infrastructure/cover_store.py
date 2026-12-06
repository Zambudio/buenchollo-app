"""Guarda en Supabase Storage la imagen de producto elegida como portada de una
categoría: la descarga (solo de las CDN de Amazon), la convierte a WebP y la
sube al bucket de las demás imágenes de chollos."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any
from urllib.parse import urlparse
from uuid import uuid4

import requests

from app.modules.submissions.application.image_processing import MAX_IMAGE_BYTES, process_image

logger = logging.getLogger(__name__)

BUCKET = "deal-images"
# Solo imágenes de producto de Amazon: nada de URLs arbitrarias (SSRF).
_ALLOWED_IMAGE_HOSTS = {"m.media-amazon.com", "images-eu.ssl-images-amazon.com", "images-na.ssl-images-amazon.com"}


class CategoryCoverStore:
    def __init__(self, client_factory: Callable[[], Any], supabase_url: str) -> None:
        self._client_factory = client_factory
        self._base_url = supabase_url.rstrip("/")

    def store(self, slug: str, image_url: str) -> str | None:
        data = self._download(image_url)
        if data is None:
            return None
        try:
            webp = process_image(data).data
        except Exception:
            logger.warning("Imagen de portada no válida para %s", slug)
            return None
        path = f"categories/{slug}-{uuid4().hex[:10]}.webp"
        self._client_factory().storage.from_(BUCKET).upload(
            path,
            webp,
            {"content-type": "image/webp", "cache-control": "31536000", "upsert": "false"},
        )
        return f"{self._base_url}/storage/v1/object/public/{BUCKET}/{path}"

    @staticmethod
    def _download(url: str) -> bytes | None:
        parsed = urlparse(url)
        if parsed.scheme != "https" or (parsed.hostname or "").lower() not in _ALLOWED_IMAGE_HOSTS:
            logger.warning("Portada de categoría rechazada: host no permitido")
            return None
        with requests.get(url, timeout=15, stream=True, allow_redirects=False) as resp:
            if resp.status_code != 200:
                return None
            chunks: list[bytes] = []
            size = 0
            for chunk in resp.iter_content(64 * 1024):
                size += len(chunk)
                if size > MAX_IMAGE_BYTES:
                    return None
                chunks.append(chunk)
        return b"".join(chunks)
