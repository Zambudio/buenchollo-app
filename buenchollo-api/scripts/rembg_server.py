"""Servidor del quitafondos, dentro del contenedor `buenchollo-rembg`.

Sustituye a `rembg s`, que mantiene el modelo cargado y, al cambiar a otro,
carga el nuevo antes de soltar el anterior. Aquí cada máscara se calcula en un
proceso aparte que termina al acabar, de una en una: nunca hay dos modelos en
memoria y en reposo no queda ninguno. Si el proceso se pasa del límite del
contenedor muere solo él, y este servidor responde un 500 y sigue.

    POST /mask?model=<modelo>   cuerpo: la foto; respuesta: PNG en grises
    GET  /                      200 si está en marcha"""

from __future__ import annotations

import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

MODELS = ("isnet-general-use", "u2net")
MAX_BYTES = 20 * 1024 * 1024
# De lo que se rechaza se lee hasta aquí, a trozos y sin guardarlo: si se cierra con
# datos por leer, la conexión se corta y el cliente no recibe el motivo.
MAX_DISCARD = 5 * MAX_BYTES
DISCARD_TIMEOUT = 10
TIMEOUT = 150  # menos que el cliente (180 s), para que reciba el motivo

_one_at_a_time = threading.Lock()


def _predict(model: str) -> None:
    """Proceso hijo: foto por la entrada estándar, máscara por la salida."""
    import io
    import types

    import onnxruntime as ort
    from PIL import Image

    # `rembg` importa al cargar el afinado de bordes (pymatting, numba, scipy), que
    # aquí no se usa: son memoria y segundos en cada petición. Se deja fuera.
    unused = types.ModuleType("rembg.bg")
    unused.remove = None
    sys.modules["rembg.bg"] = unused
    from rembg import new_session

    options = ort.SessionOptions()
    # Solo se usa una vez: reservar memoria para repetir la pasada no aporta nada.
    options.enable_cpu_mem_arena = False
    options.enable_mem_pattern = False
    image = Image.open(io.BytesIO(sys.stdin.buffer.read())).convert("RGB")
    mask = new_session(model, sess_opts=options).predict(image)[0]
    out = io.BytesIO()
    mask.save(out, format="PNG")
    sys.stdout.buffer.write(out.getvalue())


def run(model: str, photo: bytes) -> bytes:
    with _one_at_a_time:
        done = subprocess.run(
            [sys.executable, __file__, model], input=photo, stdout=subprocess.PIPE, timeout=TIMEOUT
        )
    # La descarga de un modelo que falte escribe en stderr, no aquí.
    if done.returncode or not done.stdout.startswith(b"\x89PNG"):
        raise RuntimeError(f"el proceso de {model} acabó con código {done.returncode}")
    return done.stdout


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self._reply(200, b"ok")

    def do_POST(self) -> None:
        url = urlparse(self.path)
        model = parse_qs(url.query).get("model", [""])[0]
        length = int(self.headers.get("Content-Length") or 0)
        if url.path != "/mask" or model not in MODELS or not 0 < length <= MAX_BYTES:
            self._discard(length)
            self._reply(400, "petición no válida".encode())
            return
        photo = self.rfile.read(length)
        try:
            mask = run(model, photo)
        except (RuntimeError, subprocess.TimeoutExpired, OSError) as exc:
            print(f"error: {exc}", file=sys.stderr, flush=True)
            self._reply(500, str(exc)[:200].encode())
            return
        self._reply(200, mask, "image/png")

    def _discard(self, length: int) -> None:
        self.connection.settimeout(DISCARD_TIMEOUT)
        left, deadline = min(length, MAX_DISCARD), time.monotonic() + TIMEOUT
        try:
            while left > 0 and time.monotonic() < deadline and (chunk := self.rfile.read1(min(left, 64 * 1024))):
                left -= len(chunk)
        except OSError:
            pass  # el cliente ha dejado de enviar

    def _reply(self, status: int, body: bytes, content_type: str = "text/plain; charset=utf-8") -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    if len(sys.argv) == 2:
        _predict(sys.argv[1])
    else:
        ThreadingHTTPServer(("0.0.0.0", 7000), Handler).serve_forever()
