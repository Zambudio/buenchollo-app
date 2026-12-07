"""Mover una carpeta que ya está en «Publicados» es un éxito (otra pasada o el
dueño la movió antes); cualquier otro fallo se propaga para reintentarlo."""

import pytest
import requests

from app.modules.blog_autopublish.infrastructure import google_drive
from app.modules.blog_autopublish.infrastructure.google_drive import GoogleDriveSource
from app.modules.blog_autopublish.infrastructure.local_folder import LocalFolderSource


class _Resp:
    def __init__(self, status: int, data: dict | None = None):
        self.status_code, self._data = status, data or {}
        self.ok = status < 400

    def json(self):
        return self._data

    def raise_for_status(self):
        if not self.ok:
            raise requests.HTTPError(f"{self.status_code}")


@pytest.fixture
def drive(monkeypatch):
    source = GoogleDriveSource("id", "secret", "refresh", "pending", "published")
    monkeypatch.setattr(source, "_headers", lambda: {})
    return source


def _patch_drive(monkeypatch, patch_status: int, parents: list[str]):
    monkeypatch.setattr(google_drive.requests, "patch", lambda *a, **k: _Resp(patch_status))
    monkeypatch.setattr(google_drive.requests, "get", lambda *a, **k: _Resp(200, {"parents": parents}))


def test_drive_mover_una_carpeta_ya_publicada_es_un_exito(drive, monkeypatch):
    _patch_drive(monkeypatch, 400, ["published"])
    drive.move_to_published("carpeta")


def test_drive_otro_fallo_al_mover_se_propaga(drive, monkeypatch):
    _patch_drive(monkeypatch, 500, ["pending"])
    with pytest.raises(requests.HTTPError):
        drive.move_to_published("carpeta")


def test_local_mover_una_carpeta_ya_publicada_es_un_exito(tmp_path):
    pending, published = tmp_path / "Sin publicar", tmp_path / "Publicados"
    (published / "SSD").mkdir(parents=True)
    pending.mkdir()
    LocalFolderSource(pending, published).move_to_published(str(pending / "SSD"))
    assert (published / "SSD").is_dir()
