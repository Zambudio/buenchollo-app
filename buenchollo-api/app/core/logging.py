"""Configuración de logging.

Dos formatos soportados (controlado por `Settings.log_format`):

- **`json`** (recomendado en producción/Docker): una línea JSON por log
  con `ts`, `level`, `logger`, `msg`, `request_id` y cualquier campo
  extra que se pase con `extra=...`. Pensado para que Loki, ELK o un
  agregador parsee directamente.
- **`text`** (recomendado en desarrollo): formato legible
  `ts  LEVEL [logger] [req=...] mensaje`.

El `request_id` se obtiene del `ContextVar` rellenado por
`RequestIdMiddleware`. Si no hay request en curso (p. ej. scheduler de
APScheduler o arranque de la app), aparece como `-`.

Los logs no se escriben en el hilo que los emite: van a una cola acotada y un
hilo aparte (`QueueListener`) los escribe en la salida. Si la salida se
bloquea (el 2026-12-10 el driver de logs del NAS dejó de leer y el scheduler
entero se quedó parado esperando el lock del handler), se descartan líneas en
vez de bloquear la aplicación.
"""
from __future__ import annotations

import atexit
import json
import logging
import logging.handlers
import queue
import threading
from typing import Any, TextIO

from app.core.request_id import get_request_id


# Atributos estándar de LogRecord que NO queremos duplicar en `extra` del JSON.
_LOGRECORD_RESERVED_ATTRS = {
    "name", "msg", "args", "levelname", "levelno", "pathname", "filename",
    "module", "exc_info", "exc_text", "stack_info", "lineno", "funcName",
    "created", "msecs", "relativeCreated", "thread", "threadName",
    "processName", "process", "message", "asctime", "taskName",
}


# Líneas pendientes de escribir. Llena = la salida no avanza: se descartan.
LOG_QUEUE_SIZE = 10_000
LISTENER_THREAD_NAME = "log-writer"
# Al parar, lo que se espera a que se vacíe la cola antes de abandonarla.
STOP_TIMEOUT_SECONDS = 2.0

_listener: logging.handlers.QueueListener | None = None


class _DroppingQueueHandler(logging.handlers.QueueHandler):
    """Encola sin esperar nunca: con la cola llena, la línea se pierde."""

    def enqueue(self, record: logging.LogRecord) -> None:
        try:
            self.queue.put_nowait(record)
        except queue.Full:
            pass


class _NamedQueueListener(logging.handlers.QueueListener):
    def start(self) -> None:
        self._thread = threading.Thread(target=self._monitor, name=LISTENER_THREAD_NAME, daemon=True)
        self._thread.start()


class _RequestIdFilter(logging.Filter):
    """Inyecta `record.request_id` en cada log con el valor del ContextVar."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = get_request_id() or "-"
        return True


class _JsonFormatter(logging.Formatter):
    """Formatea cada record como JSON de una sola línea."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
            "request_id": getattr(record, "request_id", "-"),
        }
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)

        # Campos extra pasados con `logger.info("...", extra={"foo": 1})`
        for key, value in record.__dict__.items():
            if key in _LOGRECORD_RESERVED_ATTRS or key in payload:
                continue
            if key.startswith("_"):
                continue
            try:
                json.dumps(value)
            except (TypeError, ValueError):
                value = repr(value)
            payload[key] = value

        return json.dumps(payload, ensure_ascii=False)


def stop_logging() -> None:
    """Vacía la cola y para el hilo escritor (al salir del proceso y en tests)."""
    global _listener
    if _listener is None:
        return
    listener, _listener = _listener, None
    # No `listener.stop()`: con la salida bloqueada, su put() y su join() esperan
    # para siempre y el proceso no podría terminar.
    try:
        listener.enqueue_sentinel()
    except queue.Full:
        return
    if listener._thread is not None:
        listener._thread.join(STOP_TIMEOUT_SECONDS)


def configure_logging(level: str, fmt: str = "json", stream: TextIO | None = None) -> None:
    """Configura el logging raíz. Llamar una sola vez al arrancar la app.

    `fmt`:
        "json" para logs estructurados (producción), "text" para legible
        (desarrollo). Cualquier otro valor cae a "text" por defensa.
    `stream`:
        salida de los logs; por defecto, stderr.
    """
    global _listener
    log_level = getattr(logging, level.upper(), logging.INFO)

    # El filtro y el formato se aplican al encolar, en el hilo que emite el log:
    # el request_id vive en un ContextVar de ese hilo.
    handler = _DroppingQueueHandler(queue.Queue(maxsize=LOG_QUEUE_SIZE))
    handler.addFilter(_RequestIdFilter())
    if fmt == "json":
        handler.setFormatter(_JsonFormatter())
    else:
        handler.setFormatter(
            logging.Formatter(
                fmt="%(asctime)s %(levelname)-7s [%(name)s] [req=%(request_id)s] %(message)s",
            )
        )

    writer = logging.StreamHandler(stream)
    writer.setFormatter(logging.Formatter("%(message)s"))

    stop_logging()
    _listener = _NamedQueueListener(handler.queue, writer)
    _listener.start()

    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(log_level)
    # APScheduler escribe dos líneas INFO por ejecución (miles al día): solo
    # avisos y errores (jobs saltados, perdidos o con fallo).
    logging.getLogger("apscheduler").setLevel(logging.WARNING)


atexit.register(stop_logging)
