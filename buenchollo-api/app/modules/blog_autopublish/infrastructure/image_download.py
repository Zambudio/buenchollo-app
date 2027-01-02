"""Descarga de imágenes cuya dirección sale de la base de datos: solo de nuestro Storage y
de Amazon, también tras una redirección, con tope de tamaño y comprobando que es una imagen."""

from __future__ import annotations

import io
from urllib.parse import urljoin, urlsplit

import requests
from PIL import Image

from app.modules.blog_autopublish.infrastructure.amazon_catalog import _IMAGE_HOSTS as AMAZON_IMAGE_HOSTS

MAX_BYTES = 15 * 1024 * 1024
MAX_PIXELS = 50_000_000
FORMATS = ("JPEG", "PNG", "WEBP")
_MAX_REDIRECTS = 3
_TIMEOUT = 30


class ImageDownloadError(ValueError):
    pass


class ImageDownloader:
    def __init__(self, storage_url: str) -> None:
        self._storage = urlsplit(storage_url)

    def __call__(self, url: str) -> bytes:
        for _hop in range(_MAX_REDIRECTS + 1):
            self._check(url)
            with requests.get(url, timeout=_TIMEOUT, stream=True, allow_redirects=False) as resp:
                if resp.is_redirect:
                    url = urljoin(url, resp.headers["location"])
                    continue
                resp.raise_for_status()
                return _image(_read(resp))
        raise ImageDownloadError("demasiadas redirecciones")

    def _check(self, url: str) -> None:
        parts = urlsplit(url)
        ours = (parts.scheme, parts.netloc) == (self._storage.scheme, self._storage.netloc)
        if ours and parts.path.startswith("/storage/v1/object/public/"):
            return
        # `netloc` entero: sin usuario ni puerto.
        if parts.scheme == "https" and parts.netloc in AMAZON_IMAGE_HOSTS:
            return
        raise ImageDownloadError(f"origen de imagen no aprobado: {parts.hostname or 'sin dirección'}")


def _read(resp: requests.Response) -> bytes:
    data = bytearray()
    for chunk in resp.iter_content(64 * 1024):
        data += chunk
        if len(data) > MAX_BYTES:
            raise ImageDownloadError("la imagen pesa demasiado")
    return bytes(data)


def _image(data: bytes) -> bytes:
    try:
        with Image.open(io.BytesIO(data), formats=FORMATS) as picture:
            if picture.width * picture.height > MAX_PIXELS:
                raise ImageDownloadError("la imagen es demasiado grande")
            picture.load()  # entera: una a medias fallaría más tarde
    except ImageDownloadError:
        raise
    except Exception as exc:  # Pillow lanza de todo con un archivo dañado
        raise ImageDownloadError("el archivo no es una imagen JPEG, PNG o WebP") from exc
    return data
