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
vez de bloquear la aplicación. Los avisos y errores tienen una reserva de la
cola que no ocupan las líneas INFO/DEBUG, y se informa periódicamente de
cuántas líneas se descartaron. Los StreamHandler propios de otros loggers
(uvicorn, uvicorn.access) se quitan para que también pasen por la cola.

Los secretos se quitan al dar formato (`core/redaction.py`), con el mensaje y la
traza ya compuestos. No sirve un `logging.Filter` en el root: no ve la traza ni se
aplica a lo que llega de otros loggers.
"""
from __future__ import annotations

import atexit
import json
import logging
import logging.handlers
import queue
import sys
import threading
import time
from typing import Any, TextIO

from app.core.redaction import redact, redact_data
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
# Parte de la cola reservada a WARNING o más grave (y al aviso de descartes).
PRIORITY_RESERVE_FRACTION = 0.1
# Cada cuánto, como mucho, se informa de las líneas descartadas.
DROP_REPORT_INTERVAL_SECONDS = 60.0
LISTENER_THREAD_NAME = "log-writer"
# Al parar, lo que se espera a que se vacíe la cola antes de abandonarla.
STOP_TIMEOUT_SECONDS = 2.0

_listener: logging.handlers.QueueListener | None = None


class _DroppingQueueHandler(logging.handlers.QueueHandler):
    """Encola sin esperar nunca: con la cola llena, la línea se pierde.

    INFO/DEBUG solo ocupan la cola hasta dejar libre la reserva; WARNING o más
    grave pueden usarla entera. Se cuentan los descartes y, al volver a haber
    hueco, se encola un aviso con el total (como mucho uno por intervalo)."""

    def __init__(self, maxsize: int):
        super().__init__(queue.Queue(maxsize=maxsize))
        self._maxsize = maxsize
        self._normal_limit = maxsize - max(1, int(maxsize * PRIORITY_RESERVE_FRACTION))
        self._lock = threading.Lock()
        self.dropped = 0
        self._last_report: float | None = None

    def enqueue(self, record: logging.LogRecord) -> None:
        limit = self._maxsize if record.levelno >= logging.WARNING else self._normal_limit
        with self._lock:
            size = self.queue.qsize()
            if size >= limit:
                self.dropped += 1
                return
            if self.dropped and self._report_due() and size + 2 <= self._maxsize:
                self._put(self.prepare(self._drop_notice()))
            self._put(record)

    def _report_due(self) -> bool:
        now = time.monotonic()
        return self._last_report is None or now - self._last_report >= DROP_REPORT_INTERVAL_SECONDS

    def _drop_notice(self) -> logging.LogRecord:
        notice = logging.LogRecord(
            __name__, logging.WARNING, __file__, 0,
            "%d líneas de log descartadas: la salida de logs no avanzaba", (self.dropped,), None,
        )
        notice.request_id = "-"
        self.dropped = 0
        self._last_report = time.monotonic()
        return notice

    def _put(self, record: logging.LogRecord) -> None:
        try:
            self.queue.put_nowait(record)
        except queue.Full:
            self.dropped += 1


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

        # Antes de serializar: sobre la línea ya escrita se podría romper el JSON.
        return json.dumps(redact_data(payload), ensure_ascii=False)


class _TextFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return redact(super().format(record))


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
    handler = _DroppingQueueHandler(LOG_QUEUE_SIZE)
    handler.addFilter(_RequestIdFilter())
    if fmt == "json":
        handler.setFormatter(_JsonFormatter())
    else:
        handler.setFormatter(
            _TextFormatter(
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
    _route_console_handlers_to_root()
    # APScheduler escribe dos líneas INFO por ejecución (miles al día): solo
    # avisos y errores (jobs saltados, perdidos o con fallo).
    logging.getLogger("apscheduler").setLevel(logging.WARNING)
    # En DEBUG escriben cada petición por dentro. `httpx` sigue en INFO: su línea
    # dice a qué motor de IA va cada llamada (docs/project/09-troubleshooting.md).
    for name in ("httpcore", "urllib3"):
        logging.getLogger(name).setLevel(logging.WARNING)


def _route_console_handlers_to_root() -> None:
    """Quita los StreamHandler a stdout/stderr de otros loggers (uvicorn y
    uvicorn.access los traen sin propagar al root) y los hace propagar: así
    también pasan por la cola. Un handler de fichero no se toca."""
    for logger in logging.Logger.manager.loggerDict.values():
        if not isinstance(logger, logging.Logger):
            continue
        console = [
            h for h in logger.handlers
            if type(h) is logging.StreamHandler and h.stream in (sys.stdout, sys.stderr, sys.__stdout__, sys.__stderr__)
        ]
        if console:
            for h in console:
                logger.removeHandler(h)
            logger.propagate = True


atexit.register(stop_logging)
