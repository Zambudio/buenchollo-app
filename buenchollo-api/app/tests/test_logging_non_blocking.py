"""Logging que no bloquea (incidente del 2026-12-10).

El driver de logs del NAS dejó de leer stdout: el hilo que escribía un log se
quedó bloqueado con el lock del handler y con él todos los demás, incluido el
bucle de APScheduler. Los logs pasan ahora por una cola acotada y un hilo
aparte: si la salida se bloquea, se descartan líneas, pero nadie espera.
"""
import io
import json
import logging
import logging.handlers
import threading

import pytest

from app.core import logging as app_logging
from app.core.request_id import _request_id_ctx


class _BlockingStream:
    """Stream cuyo write se queda colgado hasta que se libere, como un pipe lleno."""

    def __init__(self):
        self.release = threading.Event()

    def write(self, _text):
        self.release.wait()

    def flush(self):
        pass


@pytest.fixture(autouse=True)
def _restore_root_logging():
    root = logging.getLogger()
    handlers, level = root.handlers[:], root.level
    aps_level = logging.getLogger("apscheduler").level
    yield
    app_logging.stop_logging()
    root.handlers = handlers
    root.setLevel(level)
    logging.getLogger("apscheduler").setLevel(aps_level)


def test_el_root_usa_una_cola_y_apscheduler_queda_en_warning():
    app_logging.configure_logging("INFO", stream=io.StringIO())

    root = logging.getLogger()
    assert len(root.handlers) == 1
    assert isinstance(root.handlers[0], logging.handlers.QueueHandler)
    assert logging.getLogger("apscheduler").level == logging.WARNING


def test_un_stream_bloqueado_no_bloquea_a_quien_escribe_logs():
    stream = _BlockingStream()
    app_logging.configure_logging("INFO", stream=stream)
    logger = logging.getLogger("app.test")

    done = threading.Event()

    def _spam():
        for i in range(app_logging.LOG_QUEUE_SIZE * 3):
            logger.info("linea %d", i)
        done.set()

    threading.Thread(target=_spam, daemon=True).start()
    try:
        assert done.wait(timeout=10), "logger.info se bloqueó con la salida atascada"
    finally:
        stream.release.set()


def test_formato_json_con_request_id_y_traza_de_la_excepcion():
    out = io.StringIO()
    app_logging.configure_logging("INFO", fmt="json", stream=out)
    token = _request_id_ctx.set("req-123")
    try:
        try:
            raise ValueError("boom")
        except ValueError:
            logging.getLogger("app.test").exception("fallo %s", "gordo", extra={"deal_id": 7})
    finally:
        _request_id_ctx.reset(token)
    app_logging.stop_logging()

    line = json.loads(out.getvalue().strip().splitlines()[-1])
    assert line["msg"] == "fallo gordo"
    assert line["level"] == "ERROR"
    assert line["logger"] == "app.test"
    assert line["request_id"] == "req-123"
    assert line["deal_id"] == 7
    assert "ValueError: boom" in line["exc"]


def test_reconfigurar_no_deja_hilos_de_logging_huerfanos():
    app_logging.configure_logging("INFO", stream=io.StringIO())
    app_logging.configure_logging("INFO", stream=io.StringIO())
    listeners = [t for t in threading.enumerate() if t.name == app_logging.LISTENER_THREAD_NAME]
    assert len(listeners) == 1


def test_parar_el_logging_con_la_salida_bloqueada_no_cuelga_la_salida_del_proceso():
    stream = _BlockingStream()
    app_logging.configure_logging("INFO", stream=stream)
    for i in range(app_logging.LOG_QUEUE_SIZE + 10):
        logging.getLogger("app.test").info("linea %d", i)

    done = threading.Event()
    threading.Thread(target=lambda: (app_logging.stop_logging(), done.set()), daemon=True).start()
    try:
        assert done.wait(timeout=app_logging.STOP_TIMEOUT_SECONDS + 5)
    finally:
        stream.release.set()
