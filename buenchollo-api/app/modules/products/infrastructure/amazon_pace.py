"""Turno común de llamadas a Amazon entre procesos (ADR-032).

La cuenta admite una llamada por segundo y la comparten la API, el scheduler y el
blog. `wait_for_amazon_turn` es para lo que publica o hace el dueño: reserva el
siguiente hueco y espera a que llegue, poco más de un segundo como mucho. El buscador
de la web no reserva: solo pasa si no hay nadie (`store_search`).

Si la base de datos falla se llama igualmente: el turno evita errores 429, no
puede impedir una publicación."""

import logging
import threading
import time

import psycopg2

from app.core.config import Settings

logger = logging.getLogger(__name__)

SECONDS_PER_CALL = 1.1
_MAX_WAIT = 5.0
_RETRY_AFTER_FAILURE = 300.0
_TAKE_TURN = """
    INSERT INTO amazon_api_state AS s (id, next_call_at)
    VALUES (1, clock_timestamp() + make_interval(secs => %(gap)s))
    ON CONFLICT (id) DO UPDATE
    SET next_call_at = greatest(s.next_call_at, clock_timestamp()) + make_interval(secs => %(gap)s)
    RETURNING extract(epoch FROM next_call_at - clock_timestamp()) - %(gap)s
"""

_lock = threading.Lock()
_disabled_until = 0.0


def _take_turn(database_url: str) -> float:
    connection = psycopg2.connect(database_url.replace("+asyncpg", ""), connect_timeout=3)
    try:
        with connection, connection.cursor() as cursor:
            cursor.execute("SET LOCAL statement_timeout = '2s'")
            cursor.execute(_TAKE_TURN, {"gap": SECONDS_PER_CALL})
            return float(cursor.fetchone()[0])
    finally:
        connection.close()


def wait_for_amazon_turn(settings: Settings) -> None:
    global _disabled_until
    if not settings.amazon_pace_enabled or not settings.database_url or time.monotonic() < _disabled_until:
        return
    try:
        wait = _take_turn(settings.database_url)
    except Exception as exc:
        with _lock:
            _disabled_until = time.monotonic() + _RETRY_AFTER_FAILURE
        logger.warning("Sin turno común de Amazon durante 5 min (%s)", type(exc).__name__)
        return
    if wait > 0:
        time.sleep(min(wait, _MAX_WAIT))
