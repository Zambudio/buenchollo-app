"""Demanda no cubierta: búsquedas sin resultado, agregadas por texto y día.

Sin IP, usuario, sesión ni hora. Registrado en `app.core.bootstrap`."""

import asyncio
import html
import logging
import re
import time
import unicodedata
from collections.abc import Callable
from datetime import datetime, timezone
from urllib.parse import unquote

from app.core import database
from app.core.events import SearchMissed
from app.core.text import normalize
from app.modules.analytics.infrastructure.search_misses import SearchMissRepository

logger = logging.getLogger(__name__)

_MAX_LENGTH = 80
_MAX_WORDS = 8
_MAX_WORD_LENGTH = 25
_SAVE_TIMEOUT_SECONDS = 3
# Correos (también escritos sin @) y direcciones web.
_CONTACT = re.compile(
    r"@|arroba|[(\[]at[)\]]|https?:|\bwww\.|gmail|hotmail"
    r"|\b(?:icloud|live|outlook|proton|protonmail|yahoo)[\W_]+(?:com|es|me|net)\b"
    r"|[a-z0-9]\.(?:cat|com|es|eu|info|io|net|org)\b",
    re.IGNORECASE,
)
# Teléfono, DNI o tarjeta, sin contar lo que separe las cifras.
_LONG_NUMBER = re.compile(r"\d{7,}")


def _decode(raw: str) -> str:
    """Deshace los disfraces habituales al pegar: %40, &#64;, letras anchas y caracteres invisibles."""
    text = html.unescape(unquote(unquote(raw)))
    return "".join(char for char in unicodedata.normalize("NFKC", text) if unicodedata.category(char) != "Cf")


def storable_query(raw: str) -> str | None:
    """Texto que se guarda, o None si puede ser un dato personal o no es una búsqueda."""
    if len(raw) > _MAX_LENGTH:
        return None
    raw = _decode(raw)
    if _CONTACT.search(raw) or _LONG_NUMBER.search(re.sub(r"[\W_]+", "", raw)):
        return None
    query = normalize(raw)
    words = query.split()
    if len(query) < 2 or len(query) > _MAX_LENGTH or len(words) > _MAX_WORDS:
        return None
    return None if any(len(word) > _MAX_WORD_LENGTH for word in words) else query


class RepeatFilter:
    """Recargar o cambiar el orden repite la petición: cuenta una vez por ventana."""

    def __init__(
        self, seconds: float = 600, max_entries: int = 1000, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._seconds = seconds
        self._max_entries = max_entries
        self._clock = clock
        self._seen: dict[str, float] = {}

    def __len__(self) -> int:
        return len(self._seen)

    def is_new(self, query: str) -> bool:
        now = self._clock()
        seen_at = self._seen.get(query)
        if seen_at is not None and now - seen_at < self._seconds:
            return False
        self._seen.pop(query, None)
        if len(self._seen) >= self._max_entries:
            self._seen.pop(next(iter(self._seen)))
        self._seen[query] = now
        return True


_repeats = RepeatFilter()


async def _save(query: str) -> None:
    if database.AsyncSessionLocal is None:
        return
    async with database.AsyncSessionLocal() as session:
        await SearchMissRepository(session).add(query, datetime.now(timezone.utc).date())
        await session.commit()


async def on_search_missed(event: SearchMissed) -> None:
    query = storable_query(event.text)
    if query is None or not _repeats.is_new(query):
        return
    try:
        await asyncio.wait_for(_save(query), _SAVE_TIMEOUT_SECONDS)
    except Exception as exc:
        # Sin traza: el error de SQL incluiría el texto buscado.
        logger.warning("No se pudo registrar una búsqueda sin resultado (%s)", type(exc).__name__)
