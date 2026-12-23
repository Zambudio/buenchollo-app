"""El servicio del NAS: atiende a la API por la red interna de Docker.

    GET  /ping                    vivo (sin token, para Docker)
    GET  /health                  si está listo para publicar
    POST /relays                  publica un post, una sola vez por clave
    GET  /relays/{clave}          cómo quedó; un dudoso puede resolverse después
    POST /relays/{clave}/cancel   garantiza que esa clave ya no saldrá, si aún no ha salido
    POST /session/notified        el dueño ya sabe que la sesión se ha cerrado
"""

import asyncio
import base64
import contextlib
import hmac
import json
import logging
import os
import signal
import sqlite3
import sys
import threading
from collections.abc import Coroutine
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from mensajero.canal import MAX_PHOTO_BYTES
from mensajero.registro import Entry, Ledger
from mensajero.relevo import Order, Relay
from mensajero.session import KEYS_FILE, build_client, read_private
from mensajero.terminal import UserError

logger = logging.getLogger("mensajero")

PORT = 8080
MIN_TOKEN = 24
MAX_BODY = MAX_PHOTO_BYTES * 4 // 3 + 200_000
MAX_KEY = 120
ANSWER_SECONDS = 180


def data_dir() -> Path:
    return Path(os.environ.get("MENSAJERO_DATOS", "/data"))


def make_client(folder: Path) -> Any | None:
    """None sin sesión trasladada: el servicio nunca crea una."""
    session, keys = folder / "mensajero.session", read_private(folder / KEYS_FILE)
    if not session.is_file() or "api_id" not in keys or "api_hash" not in keys:
        return None
    return build_client(session, keys["api_id"], keys["api_hash"], login=False)


def lock_account(folder: Path) -> sqlite3.Connection:
    """Un solo proceso con la sesión. El bloqueo se suelta solo al terminar."""
    lock = sqlite3.connect(folder / "bloqueo.db", timeout=0, isolation_level=None, check_same_thread=False)
    try:
        lock.execute("BEGIN EXCLUSIVE")
    except sqlite3.OperationalError:
        lock.close()
        raise UserError("La sesión ya la está usando otro proceso. Para antes el servicio.") from None
    return lock


def parse_order(body: dict[str, Any]) -> Order:
    order = Order(
        key=body["clave"], channel=body["canal"], text=body["texto"], entities=body["entidades"],
        photo=base64.b64decode(body["foto"], validate=True) if body.get("foto") else None,
        expires=float(body["caduca"]),
    )
    if not (
        isinstance(order.key, str) and 0 < len(order.key) <= MAX_KEY and isinstance(order.channel, str)
        and isinstance(order.text, str) and order.text.strip() and isinstance(order.entities, list)
    ):
        raise ValueError
    return order


class Handler(BaseHTTPRequestHandler):
    relay: Relay
    loop: asyncio.AbstractEventLoop
    token: str
    timeout = 60

    def do_GET(self) -> None:
        if self.path == "/ping":
            self._answer(200, {"ok": True})
        elif self._authorized():
            if self.path == "/health":
                self._answer(200, {**self._on_loop(self._health()), "base": self.relay.ledger.base})
            elif self.path.startswith("/relays/") and (entry := self._on_loop(self._get(self.path[len("/relays/"):]))):
                self._entry(entry)
            else:
                self._answer(404, {"error": "no existe"})

    def do_POST(self) -> None:
        if not self._authorized():
            return
        parts = self.path.strip("/").split("/")
        try:
            if parts == ["relays"]:
                self._entry(self._on_loop(self.relay.send(parse_order(self._body()))))
            elif len(parts) == 3 and parts[0] == "relays" and parts[2] == "cancel" and len(parts[1]) <= MAX_KEY:
                self._entry(self._on_loop(self._cancel(parts[1])))
            elif parts == ["session", "notified"]:
                self._on_loop(self._notified())
                self._answer(200, {"ok": True})
            else:
                self._answer(404, {"error": "no existe"})
        except (KeyError, TypeError, ValueError):
            # Antes de tocar el registro: esta petición no ha hecho nada.
            self._answer(400, {"error": "petición no válida"})
        except Exception as exc:
            logger.error("Fallo atendiendo una petición: %s", type(exc).__name__)
            self._answer(500, {"error": "fallo interno"})

    # El registro solo se toca desde el hilo del bucle.
    async def _health(self) -> dict[str, Any]:
        return self.relay.health()

    async def _get(self, key: str) -> Entry | None:
        return self.relay.ledger.get(key)

    async def _cancel(self, key: str) -> Entry:
        return self.relay.cancel(key)

    async def _notified(self) -> None:
        self.relay.notified()

    def _on_loop(self, work: Coroutine[Any, Any, Any]) -> Any:
        return asyncio.run_coroutine_threadsafe(work, self.loop).result(ANSWER_SECONDS)

    def _authorized(self) -> bool:
        given = self.headers.get("Authorization", "").removeprefix("Bearer ")
        if len(self.token) >= MIN_TOKEN and hmac.compare_digest(given.encode(), self.token.encode()):
            return True
        self._answer(401, {"error": "no autorizado"})
        return False

    def _body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if not 0 < length <= MAX_BODY:
            raise ValueError
        body = json.loads(self.rfile.read(length))
        if not isinstance(body, dict):
            raise ValueError
        return body

    def _entry(self, entry: Entry) -> None:
        self._answer(200, {
            "estado": entry.state, "message_id": entry.message_id, "motivo": entry.reason,
            "final": entry.final, "base": self.relay.ledger.base,
        })

    def _answer(self, status: int, data: dict[str, Any]) -> None:
        body = json.dumps(data).encode()
        self.close_connection = True
        # Si quien preguntaba se ha ido, ya lo preguntará otra vez.
        with contextlib.suppress(OSError):
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    def log_message(self, *args: Any) -> None:
        """Sin registro de peticiones."""


async def serve(relay: Relay, token: str, port: int, stop: asyncio.Event) -> None:
    handler = type("BoundHandler", (Handler,), {"relay": relay, "loop": asyncio.get_running_loop(), "token": token})
    server = ThreadingHTTPServer(("", port), handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    watching = asyncio.create_task(relay.watch())
    try:
        await stop.wait()
    finally:
        await asyncio.to_thread(server.shutdown)
        server.server_close()
        watching.cancel()
        # Espera a que termine el envío en curso, si lo hay.
        await relay.close()


async def _run(relay: Relay, token: str) -> None:
    stop = asyncio.Event()
    asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, stop.set)
    await serve(relay, token, PORT, stop)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", stream=sys.stdout)
    os.umask(0o077)
    folder, token = data_dir(), os.environ.get("TELEGRAM_RELAY_TOKEN", "").strip()
    if len(token) < MIN_TOKEN:
        logger.error("TELEGRAM_RELAY_TOKEN falta o tiene menos de %d caracteres: no se atiende a nadie", MIN_TOKEN)
    try:
        lock = lock_account(folder)
    except UserError as exc:
        logger.error("%s", exc)
        return 1
    ledger = Ledger(folder / "registro.db")
    try:
        asyncio.run(_run(Relay(ledger, lambda: make_client(folder)), token))
    finally:
        ledger.close()
        lock.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
