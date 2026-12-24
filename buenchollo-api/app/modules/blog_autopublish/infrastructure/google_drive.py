"""Google Drive (API v3 por HTTP) con el OAuth del dueño: refresh token en el
`.env` (GOOGLE_DRIVE_*), nunca en el repo. Para conseguirlo:
`python -m scripts.blog_autopublish authorize-drive`.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import datetime

import requests

from app.modules.blog_autopublish.domain.ports import FileRef, FolderRef, SourceUnavailableError

TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com/drive/v3/files"
FOLDER_MIME = "application/vnd.google-apps.folder"
# Scope completo: hay que mover carpetas que no creó esta aplicación.
SCOPE = "https://www.googleapis.com/auth/drive"


def _reason(resp: requests.Response) -> str:
    """Código de error de Google: `invalid_grant`, `userRateLimitExceeded`…"""
    try:
        error = resp.json()["error"]
        return error if isinstance(error, str) else str(error["errors"][0]["reason"])
    except (ValueError, KeyError, IndexError, TypeError):
        return ""


def _unavailable(resp: requests.Response) -> SourceUnavailableError:
    return SourceUnavailableError(f"HTTP {resp.status_code} {_reason(resp)}".strip())


def _send(call: Callable[[], requests.Response]) -> requests.Response:
    """La respuesta, si no es una caída: un 404 o un 403 pueden ser de un archivo."""
    try:
        resp = call()
    except requests.RequestException as exc:
        raise SourceUnavailableError(f"sin respuesta ({type(exc).__name__})") from exc
    limited = resp.status_code == 403 and "LimitExceeded" in _reason(resp)
    if resp.status_code in (401, 429) or resp.status_code >= 500 or limited:
        raise _unavailable(resp)
    return resp


class GoogleDriveSource:
    def __init__(
        self,
        client_id: str,
        client_secret: str,
        refresh_token: str,
        pending_folder_id: str,
        published_folder_id: str,
    ) -> None:
        self._client_id = client_id
        self._client_secret = client_secret
        self._refresh_token = refresh_token
        self._pending = pending_folder_id
        self._published = published_folder_id
        self._token: str | None = None
        self._expires_at = 0.0

    def _headers(self) -> dict[str, str]:
        if not self._token or time.time() >= self._expires_at:
            resp = _send(lambda: requests.post(
                TOKEN_URL,
                data={
                    "client_id": self._client_id,
                    "client_secret": self._client_secret,
                    "refresh_token": self._refresh_token,
                    "grant_type": "refresh_token",
                },
                timeout=20,
            ))
            if not resp.ok:
                raise _unavailable(resp)
            data = resp.json()
            self._token = data["access_token"]
            self._expires_at = time.time() + int(data.get("expires_in", 3600)) - 60
        return {"Authorization": f"Bearer {self._token}"}

    def _list(self, query: str) -> list[dict]:
        files: list[dict] = []
        page_token: str | None = None
        while True:
            params = {
                "q": query,
                "fields": "nextPageToken, files(id, name, mimeType, createdTime)",
                "orderBy": "createdTime",
                "pageSize": 200,
                "supportsAllDrives": "true",
                "includeItemsFromAllDrives": "true",
            }
            if page_token:
                params["pageToken"] = page_token
            resp = _send(lambda: requests.get(API, params=params, headers=self._headers(), timeout=30))
            resp.raise_for_status()
            data = resp.json()
            files.extend(data.get("files", []))
            page_token = data.get("nextPageToken")
            if not page_token:
                return files

    def list_pending_folders(self) -> list[FolderRef]:
        try:
            rows = self._list(f"'{self._pending}' in parents and mimeType = '{FOLDER_MIME}' and trashed = false")
        except requests.HTTPError as exc:
            raise _unavailable(exc.response) from exc  # sin «Sin publicar» no hay nada que hacer
        return [
            FolderRef(row["id"], row["name"], datetime.fromisoformat(row["createdTime"].replace("Z", "+00:00")))
            for row in rows
        ]

    def list_files(self, folder_id: str) -> list[FileRef]:
        rows = self._list(f"'{folder_id}' in parents and trashed = false")
        return [FileRef(row["id"], row["name"], row["mimeType"]) for row in rows if row["mimeType"] != FOLDER_MIME]

    def download(self, file_id: str) -> bytes:
        resp = _send(lambda: requests.get(
            f"{API}/{file_id}",
            params={"alt": "media", "supportsAllDrives": "true"},
            headers=self._headers(),
            timeout=60,
        ))
        resp.raise_for_status()
        return resp.content

    def move_to_published(self, folder_id: str) -> None:
        resp = requests.patch(
            f"{API}/{folder_id}",
            params={
                "addParents": self._published,
                "removeParents": self._pending,
                "supportsAllDrives": "true",
                "fields": "id, parents",
            },
            headers=self._headers(),
            timeout=30,
        )
        if not resp.ok and self._published in self._parents(folder_id):
            return  # ya estaba en «Publicados» (otra pasada o el dueño): es un éxito
        resp.raise_for_status()

    def _parents(self, folder_id: str) -> list[str]:
        resp = requests.get(
            f"{API}/{folder_id}",
            params={"fields": "parents", "supportsAllDrives": "true"},
            headers=self._headers(),
            timeout=30,
        )
        resp.raise_for_status()
        return resp.json().get("parents", [])
