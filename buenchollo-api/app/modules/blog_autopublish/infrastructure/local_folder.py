"""Origen de artículos en una carpeta local (p. ej. la unidad de Google Drive
para escritorio). Lo usa el script manual; el job del NAS usa Google Drive."""

from __future__ import annotations

import mimetypes
from datetime import datetime, timezone
from pathlib import Path

from app.modules.blog_autopublish.domain.ports import FileRef, FolderRef


class LocalFolderSource:
    def __init__(self, pending_dir: Path, published_dir: Path | None = None) -> None:
        self._pending = pending_dir
        self._published = published_dir

    def list_pending_folders(self) -> list[FolderRef]:
        folders = [p for p in self._pending.iterdir() if p.is_dir()]
        refs = [
            FolderRef(str(p), p.name, datetime.fromtimestamp(p.stat().st_ctime, tz=timezone.utc))
            for p in folders
        ]
        return sorted(refs, key=lambda r: r.created_time)

    def list_files(self, folder_id: str) -> list[FileRef]:
        return [
            FileRef(str(p), p.name, mimetypes.guess_type(p.name)[0] or "application/octet-stream")
            for p in sorted(Path(folder_id).iterdir())
            if p.is_file()
        ]

    def download(self, file_id: str) -> bytes:
        return Path(file_id).read_bytes()

    def move_to_published(self, folder_id: str) -> None:
        if self._published is None:
            raise RuntimeError("Sin carpeta de publicados configurada")
        source = Path(folder_id)
        target = self._published / source.name
        if not source.exists() and target.is_dir():
            return  # ya estaba en «Publicados»
        source.rename(target)
