"""Única puerta a la cuenta: lee del chat de origen y escribe en los destinos
permitidos. Cualquier otra petición a Telegram se rechaza antes de salir."""

import asyncio
import re
import secrets
from collections.abc import Awaitable, Callable
from typing import Any

from telethon import errors
from telethon.tl import types
from telethon.tl.functions import channels, contacts, messages, users

from mensajero.terminal import UserError

REQUEST_TIMEOUT_SECONDS = 30
MAIN_CHANNEL = "buenchollotech"

_INVITE = re.compile(r"(?:https?://)?t\.me/(?:\+|joinchat/)([\w-]+)/?")
_USERNAME = re.compile(r"(?:@|(?:https?://)?t\.me/)([A-Za-z]\w{3,31})/?")

_ACCOUNT_ERRORS = (
    errors.PeerFloodError, errors.UserRestrictedError, errors.FloodError, errors.UnauthorizedError, errors.AuthKeyError,
)

Peer = types.InputPeerSelf | types.InputPeerChannel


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


class UnknownDelivery(Exception):
    """No se sabe si el mensaje llegó: no se puede repetir."""


def _key(peer: Any) -> tuple[str, int]:
    if isinstance(peer, types.InputPeerSelf):
        return ("self", 0)
    if isinstance(peer, (types.InputPeerChannel, types.InputChannel)):
        return ("channel", peer.channel_id)
    raise Forbidden("Tipo de chat no permitido")


def _usernames(chat: types.Channel) -> set[str]:
    names = {chat.username, *(u.username for u in chat.usernames or [])}
    return {name.lower() for name in names if name}


class Gateway:
    def __init__(self, invoke: Callable[[Any], Awaitable[Any]]) -> None:
        self._invoke = invoke
        self._source: types.InputPeerChannel | None = None
        self._source_names: set[str] = set()
        self._target: Peer | None = None
        # Mensajes creados aquí: los únicos que se leen fuera del origen.
        self._own_ids: set[int] = set()

    # ── Chats permitidos ──────────────────────────────────────────────────────

    async def open_source(self, reference: str) -> None:
        if self._source is not None:
            raise Forbidden("El origen ya está fijado")
        chat = await self._resolve(reference)
        self._source = types.InputPeerChannel(chat.id, chat.access_hash)
        self._source_names = {str(chat.id), *_usernames(chat)}

    def require_source(self, chat: str | None) -> None:
        """`chat`: el que figura en el enlace de un mensaje (None si solo se dio
        el número). En otro chat, ese número sería un mensaje distinto."""
        if chat is not None and chat.lower() not in self._source_names:
            raise UserError("El enlace del mensaje es de otro chat, no del chat de origen.")

    async def open_target(self, reference: str | None) -> None:
        """Mensajes guardados (None) o un canal privado de prueba. Un chat con
        nombre público se rechaza: así el canal principal no puede ser destino
        ni siquiera a través de un enlace de invitación."""
        if self._target is not None:
            raise Forbidden("El destino ya está fijado")
        if reference is None:
            self._target = types.InputPeerSelf()
            return
        chat = await self._resolve(reference)
        names = _usernames(chat)
        if MAIN_CHANNEL in names:
            raise UserError("Ese es el canal principal: la prueba nunca escribe en él.")
        if names:
            raise UserError("El destino de prueba tiene que ser un canal privado, sin nombre público.")
        # En un grupo se vería quién lo envía: el resultado no valdría para un canal.
        if not chat.broadcast or chat.megagroup or chat.gigagroup or chat.monoforum:
            raise UserError("El destino de prueba tiene que ser un canal, no un grupo.")
        if self._source is not None and chat.id == self._source.channel_id:
            raise UserError("El destino de prueba no puede ser el chat de origen.")
        self._target = types.InputPeerChannel(chat.id, chat.access_hash)

    async def _resolve(self, reference: str) -> types.Channel:
        reference = reference.strip()
        if match := _INVITE.fullmatch(reference):
            invite = await self._call(messages.CheckChatInviteRequest(match.group(1)))
            if not isinstance(invite, types.ChatInviteAlready):
                raise UserError("Tu cuenta no está en ese chat. Entra primero desde Telegram.")
            chat = invite.chat
        elif match := _USERNAME.fullmatch(reference):
            found = await self._call(contacts.ResolveUsernameRequest(match.group(1)))
            chat = found.chats[0] if found.chats else None
        else:
            raise UserError("Indica el chat con su enlace de invitación (https://t.me/+...) o su @nombre.")
        if not isinstance(chat, types.Channel) or chat.access_hash is None:
            raise UserError("Solo se admiten canales y supergrupos.")
        return chat

    # ── Lectura ───────────────────────────────────────────────────────────────

    async def is_premium(self) -> bool:
        me = await self._call(users.GetUsersRequest([types.InputUserSelf()]))
        return bool(me and me[0].premium)

    async def read_source(self, message_id: int) -> types.Message:
        return await self._read(self._source, message_id)

    async def read_result(self, message_id: int) -> types.Message:
        return await self._read(self._target, message_id)

    async def _read(self, peer: Peer | None, message_id: int) -> types.Message:
        wanted = [types.InputMessageID(message_id)]
        if isinstance(peer, types.InputPeerChannel):
            request = channels.GetMessagesRequest(types.InputChannel(peer.channel_id, peer.access_hash), wanted)
        else:
            request = messages.GetMessagesRequest(wanted)
        found = (await self._call(request)).messages
        if not found or not isinstance(found[0], types.Message):
            raise UserError("Ese mensaje no existe o no se puede leer.")
        return found[0]

    # ── Envío ─────────────────────────────────────────────────────────────────

    async def forward(self, message: types.Message) -> int:
        """Reenvío sin citar al autor original."""
        random_id = secrets.randbits(62) + 1
        return await self._send(messages.ForwardMessagesRequest(
            from_peer=self._source, id=[message.id], to_peer=self._target,
            random_id=[random_id], drop_author=True, silent=True,
        ), random_id)

    async def copy(self, message: types.Message) -> int:
        """Mensaje nuevo con el mismo texto, las mismas entidades y la misma foto.
        Los botones no se pueden copiar: Telegram solo se los permite a los bots."""
        random_id = secrets.randbits(62) + 1
        common = {
            "peer": self._target, "message": message.message, "entities": message.entities,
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
        self._check(request)
        try:
            result = await self._timed(request)
        except errors.RPCError as exc:
            _raise_if_wait(exc)
            if isinstance(exc, _ACCOUNT_ERRORS):
                raise AccountLimited(type(exc).__name__) from None
            # 4xx es un rechazo; con un 5xx Telegram pudo procesarlo antes de fallar.
            if 400 <= abs(exc.code or 0) < 500:
                raise Rejected(type(exc).__name__) from None
            raise UnknownDelivery(type(exc).__name__) from None
        except Exception as exc:
            raise UnknownDelivery(type(exc).__name__) from None
        message_id = _sent_id(result, random_id)
        if message_id is None:
            raise UnknownDelivery("respuesta sin identificador")
        self._own_ids.add(message_id)
        return message_id

    async def _call(self, request: Any) -> Any:
        self._check(request)
        try:
            return await self._timed(request)
        except errors.RPCError as exc:
            _raise_if_wait(exc)
            raise UserError(f"Telegram ha rechazado la consulta ({type(exc).__name__}).") from None
        except (OSError, TimeoutError):
            raise UserError("No hay conexión con Telegram.") from None

    async def _timed(self, request: Any) -> Any:
        return await asyncio.wait_for(self._invoke(request), REQUEST_TIMEOUT_SECONDS)

    def _check(self, request: Any) -> None:
        match request:
            case messages.CheckChatInviteRequest() | contacts.ResolveUsernameRequest():
                allowed = True
            case users.GetUsersRequest():
                allowed = all(isinstance(user, types.InputUserSelf) for user in request.id)
            case messages.ForwardMessagesRequest():
                allowed = self._is_source(request.from_peer) and self._is_target(request.to_peer)
            case messages.SendMediaRequest() | messages.SendMessageRequest():
                allowed = self._is_target(request.peer)
            case channels.GetMessagesRequest():
                allowed = self._is_source(request.channel) or (
                    self._is_target(request.channel) and self._are_own(request.id)
                )
            case messages.GetMessagesRequest():
                # Sin canal, el identificador puede ser de cualquier chat privado.
                allowed = self._are_own(request.id)
            case _:
                allowed = False
        if not allowed:
            raise Forbidden(type(request).__name__)

    def _is_source(self, peer: Any) -> bool:
        return self._source is not None and _key(peer) == _key(self._source)

    def _is_target(self, peer: Any) -> bool:
        return self._target is not None and _key(peer) == _key(self._target)

    def _are_own(self, ids: list[Any]) -> bool:
        return all(isinstance(i, types.InputMessageID) and i.id in self._own_ids for i in ids)


def _raise_if_wait(exc: errors.RPCError) -> None:
    seconds = getattr(exc, "seconds", None)
    if seconds is not None:
        raise WaitRequired(seconds) from None


def _sent_id(result: Any, random_id: int) -> int | None:
    if isinstance(result, types.UpdateShortSentMessage):
        return result.id
    for update in getattr(result, "updates", []):
        if isinstance(update, types.UpdateMessageID) and update.random_id == random_id:
            return update.id
    return None
