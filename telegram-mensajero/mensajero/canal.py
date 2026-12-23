"""La puerta del servicio: escribe en el canal principal y en ningún otro sitio.
Solo lee los últimos mensajes de ese mismo canal, y solo para saber si un envío dudoso
llegó a salir. Qué canal es está escrito aquí, no en la configuración."""

import hashlib
import secrets
from collections.abc import Collection
from typing import Any

from telethon.helpers import add_surrogate, del_surrogate, strip_text
from telethon.tl import types
from telethon.tl.functions import channels, messages, upload, users

from mensajero.gateway import Door, Rejected, sent_id, unknown

MAIN_USERNAME = "buenchollotech"
PART_BYTES = 512 * 1024
# Las tarjetas rondan 0,3 MB; varias fotos mayores a la vez no caben en la memoria del contenedor.
MAX_PHOTO_BYTES = 5 * 1024 * 1024
RECENT = 50
JPEG, PNG = b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n"


class NotReady(Exception):
    """Aún no se ha enviado nada y ahora mismo no se puede."""


def new_random_id() -> int:
    return secrets.randbits(62) + 1


def _names(chat: Any) -> set[str]:
    names = [chat.username, *(name.username for name in chat.usernames or [] if name.active)]
    return {name.lower() for name in names if name}


def is_main(chat: Any) -> bool:
    return (
        isinstance(chat, types.Channel) and bool(chat.broadcast)
        and not (chat.megagroup or chat.gigagroup or chat.monoforum)
        and MAIN_USERNAME in _names(chat) and chat.access_hash is not None
    )


def _can_post(chat: types.Channel) -> bool:
    return bool(chat.creator or (chat.admin_rights and chat.admin_rights.post_messages))


_SIMPLE = {
    "bold": types.MessageEntityBold, "italic": types.MessageEntityItalic, "underline": types.MessageEntityUnderline,
    "strikethrough": types.MessageEntityStrike, "spoiler": types.MessageEntitySpoiler, "code": types.MessageEntityCode,
    "blockquote": types.MessageEntityBlockquote, "url": types.MessageEntityUrl, "hashtag": types.MessageEntityHashtag,
}


def to_entities(items: list[dict]) -> list[Any]:
    """De las entidades de la Bot API a las de la cuenta: las posiciones se cuentan igual."""
    try:
        return [_entity(item) for item in items]
    except (KeyError, TypeError, ValueError, AttributeError):
        raise Rejected("formato no admitido") from None


def _entity(item: dict) -> Any:
    kind, offset, length = item["type"], int(item["offset"]), int(item["length"])
    if kind == "custom_emoji":
        return types.MessageEntityCustomEmoji(offset, length, int(item["custom_emoji_id"]))
    if kind == "text_link":
        return types.MessageEntityTextUrl(offset, length, str(item["url"]))
    return _SIMPLE[kind](offset, length)


def trimmed(text: str, entities: list[Any]) -> tuple[str, list[Any]]:
    """Sin espacios en los extremos, con el formato ajustado. Telegram lo exige
    (core.telegram.org/api/entities): si no, el post pierde la negrita. Al bot se lo
    hace su propio servidor."""
    text = strip_text(add_surrogate(text), entities)
    return del_surrogate(text), entities


def _icons(entities: list[Any] | None) -> int:
    return sum(isinstance(entity, types.MessageEntityCustomEmoji) for entity in entities or [])


def _same_text(one: str, other: str) -> bool:
    """Telegram puede recortar espacios."""
    return one.split() == other.split()


class PostDoor(Door):
    """Sube fotos y publica en `self._target`: un solo destino, fijado por la subclase."""

    _target: types.InputPeerChannel | None = None

    async def upload(self, photo: bytes) -> types.InputFile:
        """Subir no publica nada: un fallo aquí es seguro."""
        if not photo.startswith((JPEG, PNG)) or len(photo) > MAX_PHOTO_BYTES:
            raise Rejected("foto no admitida")
        file_id = new_random_id()
        parts = [photo[start:start + PART_BYTES] for start in range(0, len(photo), PART_BYTES)]
        for number, part in enumerate(parts):
            if not await self._call(upload.SaveFilePartRequest(file_id, number, part)):
                raise NotReady("foto no subida")
        name = "chollo.png" if photo.startswith(PNG) else "chollo.jpg"
        return types.InputFile(file_id, len(parts), name, hashlib.md5(photo, usedforsecurity=False).hexdigest())

    async def publish(
        self, text: str, entities: list[Any], photo: types.InputFile | None, random_id: int, *, silent: bool = False,
    ) -> tuple[int, bool]:
        """(identificador del mensaje, si conserva los iconos)."""
        text, entities = trimmed(text, entities)
        common = {
            "peer": self._target, "message": text, "entities": entities, "random_id": random_id, "silent": silent,
        }
        request = (
            messages.SendMediaRequest(media=types.InputMediaUploadedPhoto(photo), **common) if photo
            else messages.SendMessageRequest(**common)
        )
        result = await self._write(request)
        message_id = sent_id(result, random_id) or unknown("respuesta sin identificador")
        return message_id, _icons(_entities_of(result, message_id)) == _icons(entities)

    def _allows(self, request: Any) -> bool:
        match request:
            case upload.SaveFilePartRequest():
                return True
            case messages.SendMediaRequest():
                return self._is_target(request.peer) and isinstance(request.media, types.InputMediaUploadedPhoto)
            case messages.SendMessageRequest():
                return self._is_target(request.peer)
        return False

    def _is_target(self, peer: Any) -> bool:
        return self._target is not None and peer == self._target


def _entities_of(result: Any, message_id: int) -> list[Any] | None:
    for update in getattr(result, "updates", []):
        message = getattr(update, "message", None)
        if getattr(message, "id", None) == message_id:
            return message.entities
    return getattr(result, "entities", None)


class MainChannel(PostDoor):
    def __init__(self, invoke: Any) -> None:
        super().__init__(invoke)
        self.owner_id: int | None = None
        self.channel_id: int | None = None

    async def check(self) -> None:
        """Todo lo que tiene que cumplirse para publicar. Se mira antes de cada envío."""
        self._target = self.channel_id = None
        me = await self._call(users.GetUsersRequest([types.InputUserSelf()]))
        if not me:
            raise NotReady("cuenta no disponible")
        self.owner_id = me[0].id
        if not me[0].premium:
            raise NotReady("cuenta sin Premium")
        found = await self._call(channels.GetAdminedPublicChannelsRequest())
        chat = next(filter(is_main, found.chats), None)
        if chat is None or not _can_post(chat):
            raise NotReady("la cuenta no puede publicar en el canal principal")
        if chat.signatures or chat.signature_profiles:
            raise NotReady("el canal principal firma los mensajes")
        self._target = types.InputPeerChannel(chat.id, chat.access_hash)
        self.channel_id = chat.id

    async def find(self, text: str, since: float, known: Collection[int]) -> int | None:
        """El mensaje publicado desde `since` con ese texto, salvo los ya `known`.
        None no demuestra que no haya salido."""
        found = await self._call(messages.GetHistoryRequest(
            peer=self._target, offset_id=0, offset_date=None, add_offset=0, limit=RECENT, max_id=0, min_id=0, hash=0,
        ))
        for post in found.messages:
            if (
                isinstance(post, types.Message) and post.peer_id == types.PeerChannel(self.channel_id)
                and post.id not in known and post.date.timestamp() >= since and _same_text(post.message, text)
            ):
                return post.id
        return None

    def is_same(self, channel: str) -> bool:
        """¿Es este el canal que pide la API? (`-100…` o `@nombre`)."""
        wanted = channel.strip().lower()
        return wanted in (f"-100{self.channel_id}", f"@{MAIN_USERNAME}") and self.channel_id is not None

    def _allows(self, request: Any) -> bool:
        match request:
            case users.GetUsersRequest():
                return all(isinstance(user, types.InputUserSelf) for user in request.id)
            case channels.GetAdminedPublicChannelsRequest():
                return True
            case messages.GetHistoryRequest():
                return self._is_target(request.peer) and request.limit <= RECENT and not (
                    request.offset_id or request.offset_date or request.add_offset
                )
        return super()._allows(request)
