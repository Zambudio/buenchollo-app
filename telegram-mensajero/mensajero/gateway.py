"""Puertas a la cuenta: cada una tiene una lista cerrada de peticiones y rechaza las
demás antes de que salgan. La de aquí solo crea, lee y escribe en su propio canal
privado de prueba; la del canal principal está en `canal.py`."""

import secrets
from collections.abc import Awaitable, Callable, Iterable
from typing import Any, NoReturn

from telethon import errors
from telethon.tl import types
from telethon.tl.functions import channels, contacts, messages, users

from mensajero.network import limited
from mensajero.terminal import UserError

CHANNEL_TITLE = "Prueba de iconos BuenCholloTech"
CHANNEL_ABOUT = "Canal privado de prueba. Se puede borrar."
ANIMATED = ("application/x-tgsticker", "video/webm")

_ACCOUNT_ERRORS = (errors.PeerFloodError, errors.UserRestrictedError, errors.FloodError)


class Forbidden(Exception):
    """El código ha intentado algo fuera de lo permitido."""


class WaitRequired(Exception):
    def __init__(self, seconds: int) -> None:
        super().__init__(seconds)
        self.seconds = seconds


class Rejected(Exception):
    """Telegram ha dicho que no: es seguro que no se ha enviado."""


class AccountLimited(Exception):
    """Telegram ha limitado o cerrado la cuenta: seguir la perjudicaría."""


class SessionLost(AccountLimited):
    """Telegram ya no reconoce la sesión: hay que volver a autorizarla."""


class UnknownDelivery(Exception):
    """No se sabe si el mensaje llegó: no se puede repetir."""


def _is_ours(chat: Any) -> bool:
    """¿Es el canal que crea esta herramienta? El principal tiene nombre público y
    el de admin es un grupo: ninguno puede pasar, diga lo que diga lo guardado."""
    return (
        isinstance(chat, types.Channel) and chat.title == CHANNEL_TITLE and bool(chat.creator)
        and bool(chat.broadcast) and not (chat.megagroup or chat.gigagroup or chat.monoforum)
        and not chat.username and not chat.usernames and chat.access_hash is not None
    )


class AlreadyReceived(UnknownDelivery):
    """Telegram ya tenía un mensaje con ese `random_id`."""


class Door:
    """Lo común: comprobar antes de pedir y distinguir un rechazo de una duda."""

    def __init__(self, invoke: Callable[[Any], Awaitable[Any]]) -> None:
        self._invoke = invoke

    def _allows(self, request: Any) -> bool:
        raise NotImplementedError

    def _check(self, request: Any) -> None:
        if not self._allows(request):
            raise Forbidden(type(request).__name__)

    async def _write(self, request: Any) -> Any:
        self._check(request)
        try:
            return await self._timed(request)
        except errors.RPCError as exc:
            _raise_if_stopped(exc)
            if isinstance(exc, errors.RandomIdDuplicateError):
                raise AlreadyReceived("Telegram ya lo tenía") from None
            # 4xx es un rechazo; con un 5xx Telegram pudo procesarlo antes de fallar.
            if 400 <= abs(exc.code or 0) < 500:
                raise Rejected(type(exc).__name__) from None
            unknown(type(exc).__name__)
        except Exception as exc:
            unknown(type(exc).__name__)

    async def _call(self, request: Any) -> Any:
        try:
            return await self._timed_checked(request)
        except errors.RPCError as exc:
            _raise_failed_read(exc)

    async def _timed_checked(self, request: Any) -> Any:
        self._check(request)
        try:
            return await self._timed(request)
        except OSError:
            raise UserError("No hay conexión con Telegram.") from None

    async def _timed(self, request: Any) -> Any:
        return await limited(self._invoke(request))


class Gateway(Door):
    def __init__(self, invoke: Callable[[Any], Awaitable[Any]]) -> None:
        super().__init__(invoke)
        self._channel: types.InputPeerChannel | None = None
        # Mensajes creados aquí: los únicos que se leen o se reenvían.
        self._own_ids: set[int] = set()

    # ── Canal de prueba ───────────────────────────────────────────────────────

    async def create_channel(self) -> tuple[int, int]:
        result = await self._write(channels.CreateChannelRequest(CHANNEL_TITLE, CHANNEL_ABOUT, broadcast=True))
        # Sin mirar aún los miembros: si esa consulta fallara, se perdería cuál es el canal.
        return self._open(getattr(result, "chats", [])) or unknown("respuesta sin canal")

    async def find_channel(self) -> tuple[int, int] | None:
        """Busca por su nombre exacto un canal ya creado; el resto se descarta sin mirarlo."""
        found = await self._call(contacts.SearchRequest(CHANNEL_TITLE, limit=10))
        channel = self._open(found.chats)
        return channel if channel and await self._keep_if_alone() else None

    async def reopen_channel(self, channel_id: int, access_hash: int, own_ids: Iterable[int]) -> bool:
        """False si ya no existe, ha dejado de ser el canal de prueba o tiene más miembros."""
        try:
            found = await self._timed_checked(
                channels.GetChannelsRequest([types.InputChannel(channel_id, access_hash)])
            )
        except (errors.ChannelInvalidError, errors.ChannelPrivateError):
            return False
        except errors.RPCError as exc:
            _raise_failed_read(exc)
        if self._open(found.chats) is None or not await self._keep_if_alone():
            return False
        self._own_ids.update(own_ids)
        return True

    def _open(self, chats: Iterable[Any]) -> tuple[int, int] | None:
        chat = next(filter(_is_ours, chats), None)
        if chat is None:
            return None
        self._channel = types.InputPeerChannel(chat.id, chat.access_hash)
        return chat.id, chat.access_hash

    async def _keep_if_alone(self) -> bool:
        if await self._is_alone():
            return True
        self._channel = None
        return False

    async def _is_alone(self) -> bool:
        """¿El único miembro es el dueño? Con dos basta para saber que no."""
        peer = self._target()
        found = await self._call(channels.GetParticipantsRequest(
            types.InputChannel(peer.channel_id, peer.access_hash), types.ChannelParticipantsRecent(),
            offset=0, limit=2, hash=0,
        ))
        return found.count <= 1 and len(found.participants) <= 1

    def _target(self) -> types.InputPeerChannel:
        if self._channel is None:
            raise Forbidden("No hay canal de prueba")
        return self._channel

    # ── Lectura ───────────────────────────────────────────────────────────────

    async def is_premium(self) -> bool:
        me = await self._call(users.GetUsersRequest([types.InputUserSelf()]))
        return bool(me and me[0].premium)

    async def count_animated(self, icon_ids: list[int]) -> int:
        found = await self._call(messages.GetCustomEmojiDocumentsRequest(icon_ids))
        return sum(getattr(document, "mime_type", None) in ANIMATED for document in found)

    async def read(self, message_id: int) -> types.Message | None:
        """None si ya no existe."""
        peer = self._target()
        found = (await self._call(channels.GetMessagesRequest(
            types.InputChannel(peer.channel_id, peer.access_hash), [types.InputMessageID(message_id)]
        ))).messages
        return found[0] if found and isinstance(found[0], types.Message) else None

    # ── Envío ─────────────────────────────────────────────────────────────────

    async def publish(self, text: str, entities: list[Any]) -> int:
        random_id = secrets.randbits(62) + 1
        return await self._send(messages.SendMessageRequest(
            self._target(), text, entities=entities, random_id=random_id, silent=True, no_webpage=True,
        ), random_id)

    async def forward(self, message_id: int) -> int:
        """Reenvío sin citar al autor original."""
        random_id = secrets.randbits(62) + 1
        return await self._send(messages.ForwardMessagesRequest(
            from_peer=self._target(), id=[message_id], to_peer=self._target(),
            random_id=[random_id], drop_author=True, silent=True,
        ), random_id)

    async def copy(self, message: types.Message) -> int:
        """Mensaje nuevo con el mismo texto, las mismas entidades y la misma foto.
        Los botones no se pueden copiar: Telegram solo se los permite a los bots."""
        random_id = secrets.randbits(62) + 1
        common = {
            "peer": self._target(), "message": message.message, "entities": message.entities,
            "random_id": random_id, "silent": True, "invert_media": message.invert_media,
        }
        media = message.media
        if isinstance(media, types.MessageMediaPhoto) and isinstance(media.photo, types.Photo):
            photo = types.InputPhoto(media.photo.id, media.photo.access_hash, media.photo.file_reference)
            request = messages.SendMediaRequest(media=types.InputMediaPhoto(photo), **common)
        elif media is None or isinstance(media, types.MessageMediaWebPage):
            request = messages.SendMessageRequest(no_webpage=media is None, **common)
        else:
            raise Rejected("la copia solo admite mensajes de texto o con foto")
        return await self._send(request, random_id)

    async def _send(self, request: Any, random_id: int) -> int:
        if not await self._is_alone():
            raise UserError("Ha entrado alguien en el canal de prueba: no se envía nada más. Vuelve a hacer doble clic.")
        message_id = sent_id(await self._write(request), random_id) or unknown("respuesta sin identificador")
        self._own_ids.add(message_id)
        return message_id

    def _allows(self, request: Any) -> bool:
        match request:
            case users.GetUsersRequest():
                allowed = all(isinstance(user, types.InputUserSelf) for user in request.id)
            case messages.GetCustomEmojiDocumentsRequest():
                allowed = True
            case channels.CreateChannelRequest():
                allowed = (
                    self._channel is None and request.title == CHANNEL_TITLE
                    and bool(request.broadcast) and not (request.megagroup or request.forum)
                )
            case contacts.SearchRequest():
                allowed = self._channel is None and request.q == CHANNEL_TITLE
            case channels.GetChannelsRequest():
                allowed = self._channel is None and len(request.id) == 1
            case messages.ForwardMessagesRequest():
                allowed = (
                    self._is_channel(request.from_peer) and self._is_channel(request.to_peer)
                    and self._own_ids.issuperset(request.id)
                )
            case messages.SendMediaRequest() | messages.SendMessageRequest():
                allowed = self._is_channel(request.peer)
            case channels.GetParticipantsRequest():
                allowed = self._is_channel(request.channel)
            case channels.GetMessagesRequest():
                allowed = self._is_channel(request.channel) and all(
                    isinstance(i, types.InputMessageID) and i.id in self._own_ids for i in request.id
                )
            case _:
                allowed = False
        return allowed

    def _is_channel(self, peer: Any) -> bool:
        return (
            self._channel is not None and isinstance(peer, (types.InputPeerChannel, types.InputChannel))
            and peer.channel_id == self._channel.channel_id
        )


def unknown(reason: str) -> NoReturn:
    raise UnknownDelivery(reason) from None


def _raise_if_stopped(exc: errors.RPCError) -> None:
    """Esperas y límites de la cuenta: hay que parar del todo."""
    seconds = getattr(exc, "seconds", None)
    if seconds is not None:
        raise WaitRequired(seconds) from None
    if isinstance(exc, (errors.UnauthorizedError, errors.AuthKeyError)):
        raise SessionLost(type(exc).__name__) from None
    if isinstance(exc, _ACCOUNT_ERRORS):
        raise AccountLimited(type(exc).__name__) from None


def _raise_failed_read(exc: errors.RPCError) -> NoReturn:
    _raise_if_stopped(exc)
    raise UserError(f"Telegram ha rechazado la consulta ({type(exc).__name__}).") from None


def sent_id(result: Any, random_id: int) -> int | None:
    if isinstance(result, types.UpdateShortSentMessage):
        return result.id
    for update in getattr(result, "updates", []):
        if isinstance(update, types.UpdateMessageID) and update.random_id == random_id:
            return update.id
    return None
