"""Compara el mensaje original con el que ha llegado al destino."""

from collections.abc import Collection
from dataclasses import dataclass

from telethon.tl import types

YES, NO, PARTIAL, ABSENT, UNKNOWN = "sí", "no", "parcial", "el original no tenía", "no se sabe"

_LINKS = (types.MessageEntityTextUrl, types.MessageEntityUrl)
_STYLES = (
    types.MessageEntityBold, types.MessageEntityItalic, types.MessageEntityUnderline, types.MessageEntityStrike,
    types.MessageEntitySpoiler, types.MessageEntityBlockquote, types.MessageEntityCode, types.MessageEntityPre,
)


@dataclass(frozen=True)
class Report:
    text: str
    custom_emoji: str
    formatting: str
    links: str
    photo: str
    buttons: str
    sender: str

    @property
    def content_kept(self) -> bool:
        """Los botones no cuentan: los posts de hoy no llevan."""
        kept = (self.text, self.custom_emoji, self.formatting, self.links, self.photo)
        return self.custom_emoji == YES and all(k in (YES, ABSENT) for k in kept)

    @property
    def usable(self) -> bool:
        """Sirve para publicar: todo igual y seguro que sin remitente."""
        return self.content_kept and self.sender == NO


def custom_emoji(message: types.Message) -> set[tuple]:
    return {
        (e.offset, e.length, e.document_id)
        for e in message.entities or [] if isinstance(e, types.MessageEntityCustomEmoji)
    }


def _links(message: types.Message) -> set[tuple]:
    return {(e.offset, e.length, getattr(e, "url", None)) for e in message.entities or [] if isinstance(e, _LINKS)}


def _styles(message: types.Message) -> set[tuple]:
    # Por posición: Telegram puede partir o unir tramos seguidos del mismo formato.
    return {
        (type(e).__name__, position)
        for e in message.entities or [] if isinstance(e, _STYLES)
        for position in range(e.offset, e.offset + e.length)
    }


def _buttons(message: types.Message) -> set[tuple]:
    rows = getattr(message.reply_markup, "rows", None) or []
    return {
        (r, c, button.text, getattr(button.type, "url", None))
        for r, row in enumerate(rows) for c, button in enumerate(row.buttons)
    }


def _has_photo(message: types.Message) -> set[str]:
    return {"photo"} if isinstance(message.media, types.MessageMediaPhoto) else set()


def _kept(original: Collection, result: Collection, *, count: bool = False) -> str:
    if not original:
        return ABSENT
    kept = len(set(original) & set(result))
    if kept == len(original):
        return YES
    if not kept:
        return NO
    return f"{PARTIAL} ({kept} de {len(original)})" if count else PARTIAL


def _sender(message: types.Message) -> str:
    """¿Se ve quién lo envía? Solo es un «no» en un canal y sin rastro de autor;
    lo que no se puede asegurar es «no se sabe»."""
    header = message.fwd_from
    quoted = header is not None and (
        header.from_id or header.from_name or header.post_author or header.saved_from_id or header.saved_from_name
    )
    author = message.from_id if message.from_id != message.peer_id else None
    if (
        quoted or author or message.post_author or message.via_bot_id
        or message.via_business_bot_id or message.guestchat_via_from
    ):
        return YES
    in_channel = bool(message.post) and isinstance(message.peer_id, types.PeerChannel)
    return NO if in_channel and header is None else UNKNOWN


def compare(original: types.Message, result: types.Message) -> Report:
    return Report(
        text=YES if original.message == result.message else NO,
        custom_emoji=_kept(custom_emoji(original), custom_emoji(result), count=True),
        formatting=_kept(_styles(original), _styles(result)),
        links=_kept(_links(original), _links(result), count=True),
        photo=_kept(_has_photo(original), _has_photo(result)),
        buttons=_kept(_buttons(original), _buttons(result), count=True),
        sender=_sender(result),
    )
