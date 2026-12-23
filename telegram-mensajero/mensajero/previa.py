"""Comprobación previa, a mano y con el servicio parado: recibe por la entrada estándar
la misma petición que la API manda al servicio (`scripts/relay_sample.py`), la publica
SOLO en el canal privado de prueba con el mismo código que usa el servicio y compara el
resultado con lo pedido. No lee ningún otro chat.

    python -m mensajero.previa < peticion.json
"""

import asyncio
import json
import os
import sys
from dataclasses import fields
from typing import Any

from telethon.tl import types

from mensajero import network
from mensajero.assistant import _explain
from mensajero.canal import NotReady, PostDoor, new_random_id, to_entities
from mensajero.compare import YES, Report, compare
from mensajero.gateway import Gateway, Rejected, UnknownDelivery
from mensajero.network import limited
from mensajero.relevo import Order
from mensajero.servidor import MAX_BODY, data_dir, lock_account, make_client, parse_order
from mensajero.session import STATE_FILE, close_client, read_private
from mensajero.terminal import UserError

LABELS = {
    "text": "Texto idéntico", "custom_emoji": "Iconos animados", "formatting": "Formato", "links": "Enlaces",
    "photo": "Foto", "sender": "Muestra remitente",
}


class TestChannel(PostDoor):
    __test__ = False  # no es un test de pytest

    def __init__(self, invoke: Any, channel: tuple[int, int]) -> None:
        super().__init__(invoke)
        self._target = types.InputPeerChannel(*channel)


def read_order(raw: bytes) -> Order:
    try:
        if len(raw) > MAX_BODY:
            raise ValueError
        return parse_order(json.loads(raw))
    except (KeyError, TypeError, ValueError):
        raise UserError("No ha llegado un chollo de prueba válido. No se envía nada.") from None


def expected(order: Order) -> types.Message:
    """Lo que debe verse: Telegram quita los espacios del final, y con ellos su formato."""
    text = order.text.rstrip()
    end = len(text.encode("utf-16-le")) // 2
    entities = to_entities(order.entities)
    for entity in entities:
        entity.length = min(entity.length, end - entity.offset)
    media = types.MessageMediaPhoto() if order.photo else None
    return types.Message(id=0, peer_id=None, date=None, message=text, entities=entities, media=media)


async def run(client: Any, state: dict[str, Any], order: Order) -> Report:
    channel = state.get("channel")
    # La misma comprobación que en la prueba: canal propio, privado, con su título y sin nadie más.
    if not channel or not await Gateway(client).reopen_channel(*channel, []):
        raise UserError("No está el canal privado de prueba, o ya no es privado. No se envía nada.")
    door = TestChannel(client, channel)
    entities = to_entities(order.entities)
    photo = await door.upload(order.photo) if order.photo else None
    message_id, _ = await door.publish(order.text, entities, photo, new_random_id(), silent=True)
    reader = Gateway(client)
    if not await reader.reopen_channel(*channel, [message_id]):
        raise UserError("Publicado en el canal de prueba, pero no se puede releer.")
    result = await reader.read(message_id)
    if result is None:
        raise UserError("Publicado en el canal de prueba, pero ya no está.")
    result.message = result.message.rstrip()
    return compare(expected(order), result)


def works(report: Report) -> bool:
    """Más exigente que en la prueba: el chollo tiene que llevar de todo."""
    return report.usable and report.links == report.formatting == report.photo == YES


def render(report: Report) -> str:
    lines = [f"{LABELS[f.name]}: {getattr(report, f.name)}" for f in fields(report) if f.name in LABELS]
    return "\n".join([*lines, "", "RESULTADO: " + ("SIRVE" if works(report) else "NO SIRVE")])


async def _main(order: Order) -> Report:
    folder = data_dir()
    client = make_client(folder)
    if client is None:
        raise UserError("No hay sesión en el volumen.")
    try:
        await limited(client.connect(), network.CONNECT_SECONDS)
        return await run(client, read_private(folder / STATE_FILE), order)
    finally:
        await close_client(client)


def main() -> int:
    try:
        os.umask(0o077)
        order = read_order(sys.stdin.buffer.read(MAX_BODY + 1))
        lock = lock_account(data_dir())
        try:
            report = asyncio.run(_main(order))
        finally:
            lock.close()
    except UnknownDelivery:
        print("No se sabe si ha llegado al canal de prueba. Míralo antes de repetir.")
        return 1
    except (NotReady, Rejected) as exc:
        print(f"No se ha enviado: {exc}.")
        return 1
    except Exception as exc:
        print(_explain(exc))
        return 1
    print(render(report))
    return 0 if works(report) else 1


if __name__ == "__main__":
    sys.exit(main())
