"""Cliente de la pasarela `whatsapp-gateway` (contenedor propio en el NAS, red
interna de Docker). La pasarela va vinculada a la cuenta que administra el
Canal; aquí solo se pregunta su estado y se le pide publicar.

El token va en la cabecera `Authorization`, nunca en la URL ni en los errores.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass

import requests
from urllib3.exceptions import NewConnectionError

_TIMEOUT_STATUS = (5, 15)
# Subir la imagen y publicar; si se agota después de enviar, el resultado es desconocido.
_TIMEOUT_SEND = (5, 120)


class GatewayError(Exception):
    def __init__(self, message: str, *, status: int | None = None, unknown: bool = False, offline: bool = False):
        super().__init__(message)
        self.status = status
        # No se sabe si WhatsApp lo publicó (tiempo agotado tras enviar): no repetir.
        self.unknown = unknown
        # La pasarela no responde o WhatsApp no está vinculado: no cuenta como intento.
        self.offline = offline

    @property
    def config(self) -> bool:
        """Token distinto entre API y pasarela: problema de configuración, no del post."""
        return self.status in {401, 403}


def _never_connected(exc: requests.RequestException) -> bool:
    """Solo es seguro que no llegó si no se pudo abrir la conexión o la dirección no vale."""
    if isinstance(exc, (requests.ConnectTimeout, ValueError)):
        return True
    reason = getattr(exc.args[0], "reason", None) if exc.args else None
    return isinstance(reason, NewConnectionError)


@dataclass(frozen=True)
class GatewayStatus:
    connection: str
    me: str | None = None
    pairing_code: str | None = None
    last_error: str | None = None

    @property
    def connected(self) -> bool:
        return self.connection == "open"


class WhatsAppGatewayClient:
    def __init__(self, base_url: str, token: str, *, http=requests):
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.http = http

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.token}"}

    @staticmethod
    def _error(response) -> GatewayError:
        try:
            detail = (response.json() or {}).get("error") or ""
        except ValueError:
            detail = ""
        status = response.status_code
        # 503: WhatsApp no está vinculado (no cuenta como intento).
        # 504: enviado pero WhatsApp no lo confirmó (resultado desconocido: no repetir).
        # 500/502: fallo o rechazo al publicar (cuenta como intento).
        return GatewayError(
            f"Pasarela de WhatsApp: HTTP {status} {detail}".strip()[:300],
            status=status,
            offline=status == 503,
            unknown=status == 504,
        )

    def _get(self, path: str, params: dict | None = None) -> dict:
        try:
            response = self.http.get(
                f"{self.base_url}{path}", params=params, headers=self._headers(), timeout=_TIMEOUT_STATUS
            )
        except requests.RequestException as exc:
            raise GatewayError(f"La pasarela de WhatsApp no responde ({type(exc).__name__})", offline=True) from None
        if response.status_code != 200:
            raise self._error(response)
        return response.json() or {}

    def status(self) -> GatewayStatus:
        data = self._get("/status")
        return GatewayStatus(
            connection=str(data.get("connection") or "unknown"),
            me=data.get("me"),
            pairing_code=data.get("pairing_code"),
            last_error=data.get("last_error"),
        )

    def channel(self, *, jid: str | None = None, invite: str | None = None) -> dict:
        return self._get("/channel", {"jid": jid} if jid else {"invite": invite or ""})

    def send(self, jid: str, text: str, image: bytes | None = None, size: tuple[int, int] | None = None) -> str | None:
        body: dict = {"jid": jid, "text": text}
        if image:
            body["image_base64"] = base64.b64encode(image).decode("ascii")
            if size:
                body["width"], body["height"] = size
        try:
            response = self.http.post(
                f"{self.base_url}/send", json=body, headers=self._headers(), timeout=_TIMEOUT_SEND
            )
        except requests.RequestException as exc:
            name = type(exc).__name__
            if _never_connected(exc):
                raise GatewayError(f"La pasarela de WhatsApp no responde ({name})", offline=True) from None
            # Pudo recibirla y publicarla antes de cortarse: no repetir.
            raise GatewayError(f"La pasarela no confirmó la publicación ({name})", unknown=True) from None
        if response.status_code != 200:
            raise self._error(response)
        try:
            return (response.json() or {}).get("id")
        except ValueError:
            return None  # publicada: solo falta el identificador
