"""Subida al bucket del blog (`blog-images`, el mismo que usa el editor)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from storage3.utils import StorageException

from app.modules.blog_autopublish.domain.ports import StorageUnavailableError

BUCKET = "blog-images"


class BlogImageStore:
    def __init__(self, client_factory: Callable[[], Any], supabase_url: str) -> None:
        self._client_factory = client_factory
        self._base_url = supabase_url.rstrip("/")

    def upload(self, path: str, data: bytes, content_type: str) -> str:
        # La ruta y la imagen las hace el publicador: si falla, es el servicio.
        try:
            self._client_factory().storage.from_(BUCKET).upload(
                path,
                data,
                {"content-type": content_type, "cache-control": "31536000", "upsert": "false"},
            )
        except Exception as exc:
            if _already_there(exc):
                return self._url(path)
            raise StorageUnavailableError(f"{type(exc).__name__}: {str(exc)[:150]}") from exc
        return self._url(path)

    def _url(self, path: str) -> str:
        return f"{self._base_url}/storage/v1/object/public/{BUCKET}/{path}"


def _already_there(exc: Exception) -> bool:
    """Storage contesta con HTTP 400 o 409 y «Duplicate» en el cuerpo."""
    detail = exc.args[0] if isinstance(exc, StorageException) and exc.args else None
    return isinstance(detail, dict) and detail.get("error") == "Duplicate"
