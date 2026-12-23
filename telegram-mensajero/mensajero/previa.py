"""Comprobación previa, a mano y con el servicio parado: coge del chat de admin el
último chollo con foto e iconos, lo publica SOLO en el canal privado de prueba con el
mismo código que usa el servicio y compara el resultado.

    python -m mensajero.previa          (con TELEGRAM_ADMIN_CHANNEL_ID)
"""

import asyncio
import os
import sys
from dataclasses import fields
from typing import Any

from telethon.tl import types
from telethon.tl.functions import channels, messages

from mensajero import network
from mensajero.assistant import _explain
from mensajero.canal import NotReady, PostDoor, new_random_id
from mensajero.compare import YES, Report, compare, custom_emoji
from mensajero.gateway import Door, Gateway, Rejected, UnknownDelivery
from mensajero.network import limited
from mensajero.servidor import data_dir, lock_account, make_client
from mensajero.session import STATE_FILE, close_client, read_private
from mensajero.terminal import UserError

RECENT = 30
LABELS = {
    "text": "Texto idéntico", "custom_emoji": "Iconos animados", "formatting": "Formato", "links": "Enlaces",
    "photo": "Foto", "sender": "Muestra remitente",
}


class AdminChat(Door):
    """Lee las fotos recientes del chat de admin y nada más. Para encontrarlo usa dos
    listas de chats propios que no traen mensajes."""

    def __init__(self, invoke: Any, chat_id: str) -> None:
        super().__init__(invoke)
        self._wanted = chat_id.strip()
        self._peer: types.InputPeerChannel | None = None

    async def last_deal(self) -> types.Message:
        await self._find()
        found = await self._call(messages.SearchRequest(
            peer=self._peer, q="", filter=types.InputMessagesFilterPhotos(), min_date=None, max_date=None,
            offset_id=0, add_offset=0, limit=RECENT, max_id=0, min_id=0, hash=0,
        ))
        for message in found.messages:
            if (
                isinstance(message, types.Message) and isinstance(message.media, types.MessageMediaPhoto)
                and message.peer_id == types.PeerChannel(self._peer.channel_id) and custom_emoji(message)
            ):
                return message
        raise UserError(f"Ninguna de las últimas {RECENT} fotos del chat de admin lleva iconos animados.")

    async def _find(self) -> None:
        for request in (channels.GetGroupsForDiscussionRequest(), channels.GetAdminedPublicChannelsRequest()):
            for chat in (await self._call(request)).chats:
                if isinstance(chat, types.Channel) and f"-100{chat.id}" == self._wanted:
                    self._peer = types.InputPeerChannel(chat.id, chat.access_hash)
                    return
        raise UserError("No se encuentra el chat de admin entre los que administra la cuenta.")

    def _allows(self, request: Any) -> bool:
        match request:
            case channels.GetGroupsForDiscussionRequest() | channels.GetAdminedPublicChannelsRequest():
                return self._peer is None
            case messages.SearchRequest():
                return self._peer is not None and request.peer == self._peer
        return False


class TestChannel(PostDoor):
    __test__ = False  # no es un test de pytest

    def __init__(self, invoke: Any, channel: tuple[int, int]) -> None:
        super().__init__(invoke)
        self._target = types.InputPeerChannel(*channel)


async def run(client: Any, state: dict[str, Any], admin_chat: str) -> Report:
    channel = state.get("channel")
    # La misma comprobación que en la prueba: canal propio, privado, con su título y sin nadie más.
    if not channel or not await Gateway(client).reopen_channel(*channel, []):
        raise UserError("No está el canal privado de prueba, o ya no es privado. No se envía nada.")
    original = await AdminChat(client, admin_chat).last_deal()
    photo = await limited(client.download_media(original.media, file=bytes))
    if not photo:
        raise UserError("No se ha podido descargar la foto.")
    door = TestChannel(client, channel)
    message_id, _ = await door.publish(
        original.message, original.entities, await door.upload(photo), new_random_id(), silent=True
    )
    reader = Gateway(client)
    if not await reader.reopen_channel(*channel, [message_id]):
        raise UserError("Publicado en el canal de prueba, pero no se puede releer.")
    result = await reader.read(message_id)
    if result is None:
        raise UserError("Publicado en el canal de prueba, pero ya no está.")
    return compare(original, result)


def works(report: Report) -> bool:
    """Más exigente que en la prueba: el original tiene que llevar de todo."""
    return report.usable and report.links == report.formatting == report.photo == YES


def render(report: Report) -> str:
    lines = [f"{LABELS[f.name]}: {getattr(report, f.name)}" for f in fields(report) if f.name in LABELS]
    return "\n".join([*lines, "", "RESULTADO: " + ("SIRVE" if works(report) else "NO SIRVE")])


async def _main(admin_chat: str) -> Report:
    folder = data_dir()
    client = make_client(folder)
    if client is None:
        raise UserError("No hay sesión en el volumen.")
    try:
        await limited(client.connect(), network.CONNECT_SECONDS)
        return await run(client, read_private(folder / STATE_FILE), admin_chat)
    finally:
        await close_client(client)


def main() -> int:
    try:
        os.umask(0o077)
        lock = lock_account(data_dir())
        try:
            report = asyncio.run(_main(os.environ.get("TELEGRAM_ADMIN_CHANNEL_ID", "")))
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
