"""Límite de tiempo para todo lo que espera a Telegram, y una sola forma de decir
que se ha cortado la conexión."""

import asyncio
from collections.abc import Awaitable
from typing import TypeVar

from telethon.errors import AuthKeyNotFound, InvalidBufferError

CONNECT_SECONDS = 45
REQUEST_SECONDS = 30
CLOSE_SECONDS = 15

T = TypeVar("T")


async def limited(awaitable: Awaitable[T], seconds: float | None = None) -> T:
    """ConnectionError si no contesta a tiempo o se corta. No dice si la petición
    llegó: quien envía algo tiene que tratarlo como dudoso."""
    try:
        async with asyncio.timeout(REQUEST_SECONDS if seconds is None else seconds) as limit:
            return await awaitable
    except TimeoutError:
        if limit.expired():
            raise ConnectionError("sin respuesta") from None
        raise
    except asyncio.CancelledError:
        # Telethon cancela lo pendiente cuando se cae la conexión. Si la cancelada
        # es esta tarea, es el dueño (Ctrl+C) y no un fallo de red.
        if asyncio.current_task().cancelling():
            raise
        raise ConnectionError("conexión cerrada") from None
    except asyncio.IncompleteReadError:
        raise ConnectionError("conexión cerrada") from None
    except InvalidBufferError as exc:
        # 404: Telegram no conoce la clave de la sesión.
        if exc.code == 404:
            raise AuthKeyNotFound from None
        raise ConnectionError("respuesta no válida") from None
