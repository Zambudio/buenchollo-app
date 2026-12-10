"""Logging que no bloquea (incidente del 2026-12-10).

El driver de logs del NAS dejó de leer stdout: el hilo que escribía un log se
quedó bloqueado con el lock del handler y con él todos los demás, incluido el
bucle de APScheduler. Los logs pasan ahora por una cola acotada y un hilo
aparte: si la salida se bloquea, se descartan líneas, pero nadie espera.
"""
import io
import json
import os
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


class _GatedStream:
    """Bloquea las escrituras hasta `release`; después las guarda."""

    def __init__(self):
        self.release = threading.Event()
        self.lines: list[str] = []

    def write(self, text):
        self.release.wait()
        self.lines.append(text)

    def flush(self):
        pass


def test_los_handlers_de_uvicorn_tambien_pasan_por_la_cola():
    """uvicorn y uvicorn.access traen StreamHandler síncronos propios (sin
    propagar al root): con stdout bloqueado colgarían la API igual."""
    import sys

    names = ("uvicorn", "uvicorn.access")
    saved = {n: (logging.getLogger(n).handlers[:], logging.getLogger(n).propagate) for n in names}
    for n in names:
        logging.getLogger(n).handlers = [logging.StreamHandler(sys.stdout)]
        logging.getLogger(n).propagate = False
    file_handler = logging.FileHandler(os.devnull)
    logging.getLogger("uvicorn").addHandler(file_handler)
    try:
        app_logging.configure_logging("INFO", stream=io.StringIO())
        for n in names:
            logger = logging.getLogger(n)
            assert not any(type(h) is logging.StreamHandler for h in logger.handlers), n
            assert logger.propagate is True, n
        # Un fichero no bloquea por el pipe: se conserva.
        assert file_handler in logging.getLogger("uvicorn").handlers
    finally:
        file_handler.close()
        for n, (handlers, propagate) in saved.items():
            logging.getLogger(n).handlers = handlers
            logging.getLogger(n).propagate = propagate


def test_con_la_cola_llena_los_errores_tienen_hueco_y_se_avisa_de_los_descartes(monkeypatch):
    monkeypatch.setattr(app_logging, "LOG_QUEUE_SIZE", 50)
    monkeypatch.setattr(app_logging, "DROP_REPORT_INTERVAL_SECONDS", 0)
    stream = _GatedStream()
    app_logging.configure_logging("INFO", fmt="text", stream=stream)
    logger = logging.getLogger("app.test")

    for i in range(200):
        logger.info("relleno %d", i)
    logger.error("error importante")
    logger.critical("critico importante")

    stream.release.set()
    app_logging.stop_logging()
    output = "".join(stream.lines)
    assert "error importante" in output
    assert "critico importante" in output
    assert "relleno 199" not in output
    assert "líneas de log descartadas" in output


def test_aviso_de_descartes_espaciado_en_el_tiempo(monkeypatch):
    monkeypatch.setattr(app_logging, "LOG_QUEUE_SIZE", 50)
    monkeypatch.setattr(app_logging, "DROP_REPORT_INTERVAL_SECONDS", 3600)
    stream = _GatedStream()
    app_logging.configure_logging("INFO", fmt="text", stream=stream)
    logger = logging.getLogger("app.test")

    for _ in range(3):
        for i in range(200):
            logger.info("relleno %d", i)
        logger.error("error")

    stream.release.set()
    app_logging.stop_logging()
    assert "".join(stream.lines).count("líneas de log descartadas") == 1
