"""Envío de un post de chollo ya redactado.

Punto único para lo programado (a mano o automático) y para las pruebas del
publicador automático: el aspecto es el mismo porque es el mismo código."""

import asyncio
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from functools import partial

from app.modules.telegram.application.deal_photo import DealCardData, Number, card_data, render_card, send_deal_post
from app.modules.telegram.application.post_generator import LINK_EMOJI

# Enlace de lo automático, igual que en Chollorreria: un texto con la URL dentro.
LINK_LABEL = "Ver en Amazon"
# El 🛒 lleva encima el icono de Amazon, como en lo manual (`build_entities`).
LINK_LINE = f"{LINK_EMOJI} {LINK_LABEL}"
_BUY_LINE = re.compile(rf"^{LINK_EMOJI} (https?://\S+)$", re.M)


@dataclass(frozen=True)
class SentPost:
    # Con la URL a la vista: es la versión que se registra y la que adaptan las
    # redes que no permiten esconder un enlace detrás de un texto.
    text: str
    card: bytes | None


def _utf16(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def hide_link(text: str) -> tuple[str, str | None]:
    """El post con «🛒 Ver en Amazon» en lugar de «🛒 URL», y esa URL."""
    match = _BUY_LINE.search(text)
    if match is None:
        return text, None
    return f"{text[:match.start()]}{LINK_LINE}{text[match.end():]}", match.group(1)


def link_entity(text: str, url: str) -> dict:
    """Entidad de Telegram que pone `url` detrás del texto. Va aparte del mensaje,
    así que no hay nada que escapar en el título ni en la URL."""
    start = text.index(LINK_LINE) + len(LINK_LINE) - len(LINK_LABEL)
    return {"type": "text_link", "offset": _utf16(text[:start]), "length": _utf16(LINK_LABEL), "url": url}


@dataclass(frozen=True)
class ReadyPost:
    """Todo lo que podía fallar antes de hablar con Telegram ya está hecho."""

    text: str
    card: bytes | None
    data: DealCardData | None
    entities_for: Callable[[str], list[dict]]
    image_url: str | None
    url: str | None  # la que va escondida (solo automáticas)
    automatic: bool


async def prepare_post(
    bot,
    generator,
    *,
    text: str,
    image_url: str | None,
    current_price: Number,
    previous_price: Number,
    discount: Number,
    store: str | None,
    automatic: bool = False,
    recommended: bool = False,
) -> ReadyPost:
    """Descarga la foto y genera la tarjeta, sin enviar nada. En un hilo: bloquea.

    `automatic`: enlace detrás de un texto, foto de Amazon sin su borde blanco y
    solo con la tarjeta de oferta, con la insignia fuera del producto.
    `recommended`: el precio anterior es el recomendado, no uno que se cobrase."""
    data = card_data(
        current_price, previous_price, store, discount, recommended=recommended, clear_badge=automatic
    )
    card = await asyncio.to_thread(render_card, bot, image_url, data, trim_margin=automatic)
    shown, url = hide_link(text) if automatic else (text, None)

    def entities_for(final: str) -> list[dict]:
        entities = generator.build_entities(final, store_name=store)
        return [*entities, link_entity(final, url)] if url else entities

    entities_for(shown)  # si el texto no se puede formatear, que falle aquí
    return ReadyPost(shown, card, data, entities_for, image_url, url, automatic)


async def deliver_post(
    bot, post: ReadyPost, chat_id: str, publish: Callable[..., Awaitable[str | None]] | None = None,
) -> SentPost | None:
    """None si Telegram no lo aceptó. `publish` sustituye al envío por el bot (canal
    principal con el mensajero)."""
    send = publish or partial(asyncio.to_thread, send_deal_post)
    sent = await send(
        bot,
        text=post.text,
        entities_for=post.entities_for,
        image_url=post.image_url,
        chat_id=chat_id,
        card=post.card,
        data=post.data,
        card_only=post.automatic,
    )
    if sent is None:
        return None
    return SentPost(sent.replace(LINK_LINE, f"{LINK_EMOJI} {post.url}", 1) if post.url else sent, post.card)


async def send_post(bot, generator, *, chat_id: str, **post) -> SentPost | None:
    """Los dos pasos seguidos, para quien no reserva el envío."""
    return await deliver_post(bot, await prepare_post(bot, generator, **post), chat_id)
