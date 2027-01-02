"""Fallos del quitafondos: el cliente los distingue de los de una foto, la pasada
se para sin gastar la cola y el servidor sobrevive a la muerte de un proceso."""

import importlib.util
import io
import socket
import subprocess
import sys
import threading
import time
from contextlib import contextmanager, suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests
from PIL import Image

from app.modules.blog_autopublish.application.builder import ArticleBuilder
from app.modules.blog_autopublish.domain.ports import AIUnavailableError, CutoutUnavailableError
from app.modules.blog_autopublish.infrastructure.cutout import SECOND_MODEL
from app.modules.blog_autopublish.infrastructure.rembg_client import RembgClient
from app.tests.test_blog_autopublish_ai_outage import NOW, _run, _service, alerts  # noqa: F401
from app.tests.test_blog_autopublish_builder import (
    CATEGORIES,
    FOLDER,
    FakeAssistant,
    FakeCatalog,
    FakeCovers,
    FakeRemover,
    FakeSource,
    FakeStore,
)

SERVER = Path(__file__).parents[2] / "scripts" / "rembg_server.py"


def _png(size=(64, 64)) -> bytes:
    out = io.BytesIO()
    Image.linear_gradient("L").resize(size).save(out, "PNG")
    return out.getvalue()


@contextmanager
def _serve(handler):
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()


def _answers(status=200, body=b"", *, delay=0.0, promised=None):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            time.sleep(delay)
            self.send_response(status)
            self.send_header("Content-Length", str(promised or len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    return Handler


# ── cliente ──────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        ({"status": 500, "body": "acabó con código -9".encode()}, "HTTP 500 acabó con código -9"),
        ({"body": b"<html>hola</html>"}, "no es una máscara"),
        ({"body": _png()[:-60]}, "no es una máscara"),
        ({"body": _png()[:50], "promised": 5000}, "sin respuesta"),
        ({"body": _png(), "delay": 0.6}, "sin respuesta"),
    ],
    ids=["error-500", "html", "png-truncado", "respuesta-cortada", "lento"],
)
def test_todo_fallo_del_servicio_es_quitafondos_no_disponible(answer, reason):
    with _serve(_answers(**answer)) as url:
        with pytest.raises(CutoutUnavailableError, match=reason):
            RembgClient(url, timeout=0.3).mask(b"foto", "u2net")


def test_servicio_apagado():
    with _serve(_answers()) as url:
        pass
    with pytest.raises(CutoutUnavailableError, match="sin respuesta"):
        RembgClient(url, timeout=1).mask(b"foto", "u2net")


# ── montaje y pasada ─────────────────────────────────────────────────────────


class Counting(FakeAssistant):
    used = 0

    def __getattribute__(self, name):
        if name.startswith(("choose", "write", "product", "substitute_")):
            Counting.used += 1
        return super().__getattribute__(name)


@pytest.mark.parametrize("fails_at", [1, 2, 4])
def test_un_fallo_del_quitafondos_atraviesa_el_montaje(fails_at):
    """En la prueba inicial de cada modelo o ya a mitad del artículo."""

    class Remover(FakeRemover):
        calls = 0

        def mask(self, image, model):
            self.calls += 1
            if self.calls == fails_at:
                raise CutoutUnavailableError("caído")
            return super().mask(image, model)

    store, Counting.used = FakeStore(), 0
    builder = ArticleBuilder(FakeSource(), FakeCatalog(), Remover(), store, Counting())
    with pytest.raises(CutoutUnavailableError) as error:
        builder.build(FOLDER, CATEGORIES)
    assert ("foto de «" in str(error.value)) == (fails_at > 2), "dice qué foto, si fue una"
    if fails_at <= 2:
        assert store.uploads == [] and Counting.used == 0, "ni imágenes subidas ni IA gastada"


def test_solo_falla_el_segundo_modelo():
    class Remover(FakeRemover):
        def mask(self, image, model):
            if model == SECOND_MODEL:
                raise CutoutUnavailableError("sin memoria")
            return super().mask(image, model)

    with pytest.raises(CutoutUnavailableError, match="sin memoria"):
        ArticleBuilder(FakeSource(), FakeCatalog(), Remover(), FakeStore(), FakeAssistant(), FakeCovers()).build(FOLDER, CATEGORIES)


def test_sin_numpy_en_la_imagen_se_avisa(monkeypatch):
    monkeypatch.setitem(sys.modules, "app.modules.blog_autopublish.infrastructure.cutout", None)
    with pytest.raises(CutoutUnavailableError, match="reconstruir la imagen"):
        ArticleBuilder(FakeSource(), FakeCatalog(), FakeRemover(), FakeStore(), None, FakeCovers()).build(FOLDER, CATEGORIES)


def test_la_pasada_se_para_sin_gastar_la_cola_y_con_un_solo_aviso(alerts):  # noqa: F811
    from datetime import timedelta

    service = _service([CutoutUnavailableError("u2net: HTTP 500")])
    for hour in range(5):
        assert "parado: el quitafondos" in _run(service, NOW + timedelta(hours=hour))
    assert service.tried == ["c0"] * 5, "no prueba más carpetas"
    assert service.imports.known == set()
    assert len(alerts) == 1 and "el quitafondos no funciona" in alerts[0] and "u2net: HTTP 500" in alerts[0]
    assert "carpeta «Carpeta 0»" in alerts[0]


def test_el_aviso_de_la_ia_sigue_diciendo_que_es_la_ia(alerts):  # noqa: F811
    _run(_service([AIUnavailableError("caída")]))
    assert "la IA no funciona" in alerts[0]


# ── servidor del contenedor ──────────────────────────────────────────────────

CHILD = """
import os, sys, time
photo = sys.stdin.buffer.read()
if photo == b"muere":
    os._exit(9)
with open(os.environ["TRACE"], "a") as trace:
    trace.write("entra\\n"); trace.flush(); time.sleep(0.2); trace.write("sale\\n")
sys.stdout.buffer.write(b"\\x89PNG" + sys.argv[1].encode())
"""


@pytest.fixture
def server(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("rembg_server", SERVER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    child = tmp_path / "hijo.py"
    child.write_text(CHILD)
    monkeypatch.setattr(module, "__file__", str(child))
    monkeypatch.setenv("TRACE", str(tmp_path / "trace"))
    monkeypatch.setattr(module.Handler, "log_message", lambda *args: None)
    with _serve(module.Handler) as url:
        yield url, tmp_path / "trace", module


def test_nunca_hay_dos_modelos_a_la_vez(server):
    url, trace, _module = server
    models = ["isnet-general-use", "u2net", "isnet-general-use"]
    answers = {}
    threads = [
        threading.Thread(target=lambda i=i, m=m: answers.update({i: requests.post(f"{url}/mask?model={m}", data=b"x")}))
        for i, m in enumerate(models)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert [answers[i].content for i in range(3)] == [b"\x89PNG" + m.encode() for m in models]
    assert trace.read_text().split() == ["entra", "sale"] * 3


def test_si_el_proceso_muere_el_servidor_sigue(server):
    url, _trace, _module = server
    dead = requests.post(f"{url}/mask?model=u2net", data=b"muere")
    assert dead.status_code == 500 and "código" in dead.text
    assert requests.post(f"{url}/mask?model=u2net", data=b"x").status_code == 200
    assert requests.get(url).status_code == 200


def test_un_proceso_colgado_se_corta(server, monkeypatch):
    url, _trace, module = server
    monkeypatch.setattr(module, "TIMEOUT", 0.01)
    assert requests.post(f"{url}/mask?model=u2net", data=b"x").status_code == 500


@pytest.mark.parametrize(("path", "body"), [("/mask?model=otro", b"x"), ("/mask", b"x"), ("/x?model=u2net", b"x"), ("/mask?model=u2net", b"")])
def test_peticion_no_valida(server, path, body):
    assert requests.post(server[0] + path, data=body).status_code == 400


def test_una_foto_demasiado_grande_recibe_su_400(server):
    """Sin leerla, la conexión se corta a mitad de subida. En Linux `requests` recupera el 400 aun así; en Windows, no."""
    url, _trace, module = server
    body = bytes(module.MAX_BYTES + 5 * 1024 * 1024)
    for _ in range(3):
        assert requests.post(f"{url}/mask?model=u2net", data=body).status_code == 400
    assert requests.post(f"{url}/mask?model=u2net", data=b"x").status_code == 200


def test_descartar_a_cuentagotas_tiene_un_tope_de_tiempo(server, monkeypatch):
    url, _trace, module = server
    monkeypatch.setattr(module, "TIMEOUT", 0.5)
    with socket.create_connection(("127.0.0.1", int(url.rsplit(":", 1)[1])), timeout=0.1) as client:
        client.sendall(b"POST /mask?model=u2net HTTP/1.1\r\nHost: x\r\nContent-Length: 50000000\r\n\r\n")
        answer, limit = b"", time.monotonic() + 5
        while not answer and time.monotonic() < limit:
            client.sendall(b"x")
            with suppress(TimeoutError):
                answer = client.recv(100)
    assert b" 400 " in answer


def test_lo_que_no_vale_se_descarta_por_trozos_y_con_limite(server, monkeypatch):
    _url, _trace, module = server
    reads = []

    class Body:
        def read1(self, size):
            reads.append(size)
            return bytes(size)

    handler = object.__new__(module.Handler)
    handler.rfile, handler.connection = Body(), SimpleNamespace(settimeout=lambda seconds: None)
    handler._discard(10 * module.MAX_DISCARD)
    assert sum(reads) == module.MAX_DISCARD
    assert max(reads) <= 64 * 1024, "nunca la foto entera en memoria"


def test_quien_no_manda_lo_que_anuncia_no_deja_colgado_el_servidor(server, monkeypatch):
    url, _trace, module = server
    monkeypatch.setattr(module, "DISCARD_TIMEOUT", 0.2)
    host, port = url.removeprefix("http://").split(":")
    with socket.create_connection((host, int(port)), timeout=5) as client:
        client.sendall(b"POST /mask?model=otro HTTP/1.0\r\nContent-Length: 1000\r\n\r\nx")
        assert b" 400 " in client.recv(100)


def test_el_servidor_solo_usa_la_biblioteca_estandar_al_arrancar():
    """Lo pesado se importa en el proceso hijo: en reposo no ocupa memoria."""
    code = f"import runpy, sys; runpy.run_path({str(SERVER)!r}); print([m for m in ('rembg', 'numpy', 'PIL') if m in sys.modules])"
    assert subprocess.run([sys.executable, "-c", code], capture_output=True, text=True).stdout.strip() == "[]"
