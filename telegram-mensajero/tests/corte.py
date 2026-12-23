"""Ejecuta el recorrido con el cliente real de Telethon y una red que falla.

    python -m tests.corte <fallo>

En un proceso aparte: así se ve lo mismo que vería el dueño en la ventana."""

import asyncio
import datetime
import gc
import os
import signal
import socket
import struct
import sys
import threading
import time

from telethon import errors
from telethon.crypto import AuthKey
from telethon.tl import types
from telethon.tl.functions import channels, messages, updates, users

from mensajero import assistant, network, session

LIMIT = 1.0
NEW, KNOWN = "sin sesión", "con sesión"


def serve(answer):
    """Servidor local: `answer` son los bytes que contesta, o None si se calla."""
    listener = socket.create_server(("127.0.0.1", 0))

    def attend(connection):
        connection.recv(4096)
        if answer is None:
            time.sleep(60)
        connection.sendall(answer)
        connection.close()

    def loop():
        while True:
            threading.Thread(target=attend, args=(listener.accept()[0],), daemon=True).start()

    threading.Thread(target=loop, daemon=True).start()
    return listener.getsockname()[1]


def transport_error(code):
    return struct.pack("<iii", -code, -code, -code)


class Sender:
    """Conexión ya abierta: contesta hasta llegar a la petición que se corta."""

    def __init__(self, kind, failure):
        self.kind, self.failure = kind, failure

    def send(self, request, ordered=False):
        request = getattr(request, "query", request)
        future = asyncio.get_running_loop().create_future()
        if not isinstance(request, self.kind):
            future.set_result(self._answer(request))
        elif self.failure == "cancela":
            asyncio.get_running_loop().call_later(0.05, future.cancel)
        elif self.failure == "ctrl-c":
            asyncio.get_running_loop().call_later(0.05, signal.raise_signal, signal.SIGINT)
        elif self.failure == "cierra":
            future.set_exception(asyncio.IncompleteReadError(b"", 8))
        return future

    @staticmethod
    def _answer(request):
        now = datetime.datetime.now(datetime.timezone.utc)
        match request:
            case updates.GetStateRequest():
                return types.updates.State(1, 1, now, 1, 0)
            case users.GetUsersRequest():
                return [types.User(id=1, premium=True)]
            case messages.GetCustomEmojiDocumentsRequest():
                return []
        raise errors.RPCError(request, "INESPERADO", 400)


def main(place, failure):
    build = session.build_client

    def client(path, *keys, login):
        real = build(path, *keys, login=login)
        if place in (NEW, KNOWN):
            real.session.set_dc(2, "127.0.0.1", port)
            if place == KNOWN and not login:
                real._sender.auth_key.key = bytes(range(256))
                real.session.auth_key = AuthKey(bytes(range(256)))
            return real

        async def connect():
            pass

        real.connect = connect
        real._sender.send = Sender(
            {"consulta": updates.GetStateRequest, "canal": channels.CreateChannelRequest}[place], failure,
        ).send
        return real

    if place in (NEW, KNOWN):
        port = serve({"calla": None, "cierra": b"", "404": transport_error(404), "429": transport_error(429)}[failure])
    network.CONNECT_SECONDS = network.REQUEST_SECONDS = network.CLOSE_SECONDS = LIMIT
    assistant.build_client = client
    assistant.require_console = lambda: None
    path = session.session_path()
    session.protect_folder(path)
    session.write_private(path.parent / session.KEYS_FILE, {"api_id": 1, "api_hash": "0" * 32})
    started = time.monotonic()
    code = assistant.main()
    gc.collect()
    print(f"código {code}, {time.monotonic() - started:.0f} s")


if __name__ == "__main__":
    os.environ.pop("MENSAJERO_COMMIT", None)
    main(*sys.argv[1:])
