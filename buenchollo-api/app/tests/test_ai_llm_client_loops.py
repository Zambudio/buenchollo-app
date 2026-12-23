"""TD-92: cada tarea del scheduler usa su propio `asyncio.run()`. Un cliente async
sin cerrar lo cerraba el recolector dentro de la tarea siguiente, con las
conexiones de un bucle ya terminado: «Event loop is closed»."""

import asyncio
import gc
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.core.config import Settings
from app.modules.ai.infrastructure.llm_client import OpenAICompatibleLLMClient


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"  # la conexión queda abierta, como con OpenAI

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        body = json.dumps({
            "id": "x", "object": "chat.completion", "created": 0, "model": "m",
            "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": "hola"}}],
        }).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def server():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}/v1"
    httpd.shutdown()
    httpd.server_close()


def _client(url):
    return OpenAICompatibleLLMClient(Settings(ai_base_url=url, ai_api_key="k", ai_model="m", openai_api_key=""))


def test_una_tarea_no_deja_clientes_que_fallen_en_la_siguiente(server):
    errors = []

    async def first_job():
        client = _client(server)
        client.cycle = client  # solo lo libera el recolector, más tarde
        result = await client.agenerate_text([{"role": "user", "content": "x"}])
        assert result.content == "hola"

    async def next_job():
        asyncio.get_running_loop().set_exception_handler(lambda _, context: errors.append(context["exception"]))
        gc.collect()
        await asyncio.sleep(0.05)
        gc.collect()

    gc.disable()
    try:
        asyncio.run(first_job())
        asyncio.run(next_job())
    finally:
        gc.enable()
    assert errors == []


def test_el_mismo_cliente_sirve_en_varias_tareas_y_a_la_vez(server):
    client = _client(server)

    async def job():
        results = await asyncio.gather(*(
            client.agenerate_text([{"role": "user", "content": "x"}]) for _ in range(3)
        ))
        return [r.content for r in results]

    assert asyncio.run(job()) == ["hola"] * 3
    assert asyncio.run(job()) == ["hola"] * 3
    assert client._async_client is None
