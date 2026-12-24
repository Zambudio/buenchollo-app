"""Límite de tamaño del cuerpo de las peticiones (ASGI puro).

Uno por defecto para toda la API y otro propio para las rutas de `limits`.

FastAPI lee el JSON entero, y Starlette todo el multipart (volcando a disco),
antes de ejecutar dependencias o handler, así que el límite debe aplicarse
antes: por `Content-Length` declarado y contando bytes en cuerpos chunked.
"""

import json
from collections.abc import Mapping

from starlette.types import ASGIApp, Message, Receive, Scope, Send

# El cuerpo legítimo más grande es un artículo del blog: 300 000 caracteres de
# documento (`blog/domain/content.py`) más el resto de sus campos.
DEFAULT_MAX_BYTES = 1024 * 1024
DEFAULT_DETAIL = "La petición supera el tamaño máximo permitido (1 MB)"
IMAGE_DETAIL = "La imagen supera el máximo de 5 MB"


class _BodyTooLarge(Exception):
    pass


class BodyLimitMiddleware:
    def __init__(self, app: ASGIApp, limits: Mapping[str, int], detail: str = IMAGE_DETAIL) -> None:
        self.app = app
        self.limits = dict(limits)
        self.detail = detail

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = scope["path"]
        limit = self.limits.get(path, DEFAULT_MAX_BYTES)
        detail = self.detail if path in self.limits else DEFAULT_DETAIL

        declared = dict(scope["headers"]).get(b"content-length", b"")
        if declared.isdigit() and int(declared) > limit:
            await self._reject(send, detail)
            return

        received = 0
        started = False
        exceeded = False

        async def limited_receive() -> Message:
            nonlocal received, exceeded
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    exceeded = True
                    raise _BodyTooLarge
            return message

        async def tracking_send(message: Message) -> None:
            nonlocal started
            if exceeded:
                # FastAPI convierte el error de lectura en un 400: lo sustituimos por 413.
                if not started:
                    started = True
                    await self._reject(send, detail)
                return
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracking_send)
        except _BodyTooLarge:
            if not started:
                started = True
                await self._reject(send, detail)

    async def _reject(self, send: Send, detail: str) -> None:
        body = json.dumps({"detail": detail}).encode()
        await send(
            {
                "type": "http.response.start",
                "status": 413,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode()),
                    (b"connection", b"close"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})
