"""Foto de cada publicación de chollo en Telegram.

Punto único para todos los envíos de un chollo con foto (panel, publicaciones
programadas, republicación al canal Admin y copia de WhatsApp): intenta la
tarjeta «Simple claro» (`deal_card.py`) y, si no se puede, publica la foto del
producto tal cual, como siempre. Nunca bloquea una publicación:

- sin precio anterior, o anterior ≤ actual → foto original;
- la foto no se descarga (tras reintentar) o no se puede leer → foto original;
- falla la composición → foto original;
- Telegram rechaza la tarjeta (4xx) → se envía la foto original;
- `DEAL_CARD_ENABLED=false` → foto original.

Si el envío de la tarjeta falla por algo transitorio y seguro que no llegó
(conexión reiniciada o sin conectar, 429, 5xx), se reintenta la tarjeta antes
de pasar a la foto original. Si Telegram no responde (tiempo de lectura
agotado, conexión cerrada sin respuesta), la foto pudo llegar igualmente: se da
por enviada y no se reintenta, para no duplicar un post en el canal público.

Cuando un post que debía llevar tarjeta sale con la foto original, se avisa al
canal Admin (producto, motivo y enlace).
"""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable
from decimal import Decimal

from app.core.config import get_settings
from app.modules.telegram.application.deal_card import DealCardData, build_deal_card, card_is_applicable
from app.modules.telegram.application.post_generator import strip_price_lines, with_price_lines

logger = logging.getLogger(__name__)

Number = float | Decimal | int | None

# Intentos extra (tras el primero) de la descarga de la foto y del envío de la tarjeta.
DOWNLOAD_RETRIES = 2
DOWNLOAD_RETRY_SECONDS = 1.0
CARD_SEND_RETRIES = 2

_URL = re.compile(r"https?://\S+")


def store_name_of(deal) -> str | None:
    """Nombre de la tienda de un chollo (`Deal` con `store` cargada), o None."""
    name = getattr(getattr(deal, "store", None), "name", None)
    return name if isinstance(name, str) and name.strip() else None


def card_data(
    current_price: Number, previous_price: Number, store: str | None, discount: Number = None
) -> DealCardData | None:
    """Datos de la tarjeta, o None si falta o no se entiende el precio actual.

    `discount` es el porcentaje que lleva el texto del post: la insignia muestra
    el mismo (si no viene o no es positivo, se calcula de los precios)."""
    try:
        if current_price is None:
            return None
        pct = int(discount) if discount is not None and int(discount) > 0 else None
        return DealCardData(
            current_price=float(current_price),
            previous_price=float(previous_price) if previous_price is not None else None,
            store=store.strip() if isinstance(store, str) else "",
            discount=pct,
        )
    except (TypeError, ValueError):
        return None


def deal_card_data(deal) -> DealCardData | None:
    """Datos de la tarjeta de un chollo (`Deal`) con su tienda ya cargada."""
    return card_data(
        getattr(deal, "current_price", None),
        getattr(deal, "previous_price", None),
        store_name_of(deal),
        getattr(deal, "discount_percentage", None),
    )


def render_card(bot, image_url: str | None, data: DealCardData | None) -> bytes | None:
    """Tarjeta JPEG para `image_url`, o None (se publicará la foto original)."""
    if not image_url or data is None or not get_settings().deal_card_enabled:
        return None
    try:
        image = _download_with_retries(bot, image_url)
        if not image:
            logger.warning("Tarjeta de oferta: no se pudo descargar la foto; se usa la original")
            return None
        return build_deal_card(data, image)
    except Exception:
        logger.warning("Tarjeta de oferta no disponible; se usa la foto original", exc_info=True)
        return None


def _download_with_retries(bot, image_url: str) -> bytes | None:
    for attempt in range(DOWNLOAD_RETRIES + 1):
        if attempt:
            time.sleep(DOWNLOAD_RETRY_SECONDS)
        try:
            image = bot.download_image(image_url)
        except Exception:
            logger.warning("Tarjeta de oferta: fallo al descargar la foto (intento %d)", attempt + 1, exc_info=True)
            image = None
        if image:
            return image
    return None


def caption_for(text: str, *, card_sent: bool, data: DealCardData | None) -> str:
    """Texto del post según la imagen: con tarjeta, sin las líneas de precio y
    ahorro (ya están en la imagen); sin ella, con esas líneas aunque la plantilla
    las omitiera, para que ningún post salga sin precio."""
    if card_sent:
        return strip_price_lines(text)
    if data is None:
        return text
    return with_price_lines(text, data.current_price, data.previous_price, data.discount)


def send_deal_post(
    bot,
    *,
    text: str,
    entities_for: Callable[[str], list[dict]],
    image_url: str | None,
    chat_id: str | None,
    card: bytes | None,
    data: DealCardData | None = None,
) -> str | None:
    """Publica el post con la tarjeta si la hay; si no, con la foto original.

    Devuelve el texto que salió (para registrarlo y para la copia de WhatsApp)
    o None si no se pudo publicar. `entities_for` calcula las entidades del
    texto final (cambia según lleve o no las líneas de precio)."""
    reason = None
    if card:
        caption = caption_for(text, card_sent=True, data=data)
        for attempt in range(CARD_SEND_RETRIES + 1):
            if bot.send_photo_bytes(card, chat_id=chat_id, caption=caption, entities=entities_for(caption)):
                return caption
            if getattr(bot, "last_delivery_unknown", False):
                logger.warning("Telegram no respondió al enviar la tarjeta; se da por enviada para no duplicar")
                return caption
            wait = getattr(bot, "last_retry_after", None)
            if wait is None or attempt == CARD_SEND_RETRIES:
                break
            logger.warning("Fallo transitorio al enviar la tarjeta (%s); reintento en %.0f s",
                           getattr(bot, "last_error", None), wait)
            time.sleep(wait)
        reason = f"Telegram no aceptó la tarjeta: {getattr(bot, 'last_error', None) or 'error desconocido'}"
        logger.warning("%s; se envía la foto original", reason)
    elif image_url and data is not None and card_is_applicable(data) and get_settings().deal_card_enabled:
        reason = "no se pudo generar la tarjeta (foto del producto no disponible o ilegible)"
    caption = caption_for(text, card_sent=False, data=data)
    if bot.send_preformatted(text=caption, entities=entities_for(caption), image_url=image_url, chat_id=chat_id):
        if reason:
            _alert_original_photo(bot, text, reason)
        return caption
    return None


def _alert_original_photo(bot, text: str, reason: str) -> None:
    """Aviso al canal Admin: un post que debía llevar tarjeta salió con la foto
    original (y las líneas de precio). Nunca lanza."""
    admin_chat = (get_settings().telegram_admin_channel_id or "").strip()
    if not admin_chat:
        return
    product = next((line.strip() for line in text.splitlines() if line.strip()), "chollo")
    link = _URL.search(text)
    message = f"⚠️ Publicado con la foto original (sin tarjeta): {product}\nMotivo: {reason}"
    if link:
        message += f"\n{link.group(0)}"
    try:
        bot.send_admin_notification(message, chat_id=admin_chat)
    except Exception:
        logger.warning("No se pudo avisar al canal Admin de la foto original", exc_info=True)
