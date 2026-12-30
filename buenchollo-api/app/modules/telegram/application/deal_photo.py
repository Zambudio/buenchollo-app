"""Foto de cada publicación de chollo en Telegram.

Punto único para todos los envíos de un chollo con foto (panel, publicaciones
programadas, republicación al canal Admin y copia de WhatsApp): intenta la
tarjeta «Simple claro» (`deal_card.py`) y, si no se puede, publica la foto del
producto tal cual, como siempre. Nunca bloquea una publicación:

- sin precio anterior, o anterior ≤ actual → foto original;
- la foto no se descarga (tras reintentar) o no se puede leer → foto original;
- falla la composición → foto original;
- Telegram rechaza la tarjeta (4xx, o 429 con una espera excesiva) → foto original;
- `DEAL_CARD_ENABLED=false` → foto original.

Si el envío de la tarjeta falla y es seguro que no llegó (no se pudo conectar;
conexión reiniciada o rota mientras `RESET_IS_RETRYABLE`; 429 con su
`retry_after`), se reintenta la tarjeta, dentro de un plazo total real (cada
petición ajusta su timeout al tiempo que quede), antes de pasar a la foto
original. Con cualquier otro fallo (tiempo de lectura
agotado, conexión cerrada sin respuesta, 5xx, error de transporte desconocido)
la foto pudo llegar: se da por enviada, sin reintento ni foto original, para no
duplicar un post en el canal público.

Cada post que debía llevar tarjeta y sale con la foto original deja un único
`warning` en el log con el motivo.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from decimal import Decimal

from app.core.config import get_settings
from app.modules.deals.domain.price_reference import has_recommended_price
from app.modules.telegram.application.deal_card import DealCardData, build_deal_card, card_is_applicable
from app.modules.telegram.application.delivery import in_doubt
from app.modules.telegram.application.photo_trim import trim_white_margin
from app.modules.telegram.application.post_generator import strip_price_lines, with_price_lines

logger = logging.getLogger(__name__)

Number = float | Decimal | int | None

# Intentos extra (tras el primero) de la descarga de la foto y del envío de la
# tarjeta, dentro de un plazo total: cada intento recibe ese plazo y el cliente
# ajusta su timeout al tiempo que quede, y no se empieza un intento con menos
# margen que `MIN_ATTEMPT_SECONDS`. El worker de programaciones publica de uno
# en uno y no debe quedarse atascado en un chollo.
DOWNLOAD_RETRIES = 2
DOWNLOAD_RETRY_SECONDS = 1.0
DOWNLOAD_BUDGET_SECONDS = 15.0
CARD_SEND_RETRIES = 2
CARD_SEND_BUDGET_SECONDS = 30.0
MIN_ATTEMPT_SECONDS = 2.0


def store_name_of(deal) -> str | None:
    """Nombre de la tienda de un chollo (`Deal` con `store` cargada), o None."""
    name = getattr(getattr(deal, "store", None), "name", None)
    return name if isinstance(name, str) and name.strip() else None


def card_data(
    current_price: Number, previous_price: Number, store: str | None, discount: Number = None,
    *, recommended: bool = False, clear_badge: bool = False,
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
            recommended=recommended,
            clear_badge=clear_badge,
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
        recommended=has_recommended_price(deal),
    )


def render_card(
    bot, image_url: str | None, data: DealCardData | None, *, trim_margin: bool = False
) -> bytes | None:
    """Tarjeta JPEG para `image_url`, o None (se publicará la foto original).

    `trim_margin` recorta antes el borde blanco de la foto (lo automático usa la
    de Amazon tal cual; a mano la recorta el dueño)."""
    if not image_url or data is None or not get_settings().deal_card_enabled:
        return None
    try:
        image = _download_with_retries(bot, image_url)
        if not image:
            logger.info("Tarjeta de oferta: no se pudo descargar la foto")
            return None
        return build_deal_card(data, trim_white_margin(image) if trim_margin else image)
    except Exception:
        # El warning de la foto original lo deja `send_deal_post`.
        logger.info("Tarjeta de oferta no disponible", exc_info=True)
        return None


def _has_room(deadline: float, wait: float = 0.0) -> bool:
    """¿Cabe otro intento (tras esperar `wait`) antes del plazo?"""
    return deadline - time.monotonic() - wait >= MIN_ATTEMPT_SECONDS


def _download_with_retries(bot, image_url: str) -> bytes | None:
    deadline = time.monotonic() + DOWNLOAD_BUDGET_SECONDS
    for attempt in range(DOWNLOAD_RETRIES + 1):
        if attempt:
            if not _has_room(deadline, DOWNLOAD_RETRY_SECONDS):
                break
            time.sleep(DOWNLOAD_RETRY_SECONDS)
        try:
            image = bot.download_image(image_url, deadline=deadline)
        except Exception:
            logger.info("Tarjeta de oferta: fallo al descargar la foto (intento %d)", attempt + 1, exc_info=True)
            image = None
        if image:
            return image
    return None


def caption_for(text: str, *, card_sent: bool, data: DealCardData | None) -> str:
    """Texto del post según la imagen: con tarjeta, sin las líneas de precio y
    ahorro (ya están en la imagen); sin ella, con esas líneas aunque la plantilla
    las omitiera, para que ningún post salga sin precio. Sin datos de tarjeta (el
    collage del resumen semanal), el texto tal cual."""
    if data is None:
        return text
    if card_sent:
        return strip_price_lines(text)
    return with_price_lines(text, data.current_price, data.previous_price, data.discount,
                            recommended=data.recommended)


def send_deal_post(
    bot,
    *,
    text: str,
    entities_for: Callable[[str], list[dict]],
    image_url: str | None,
    chat_id: str | None,
    card: bytes | None,
    data: DealCardData | None = None,
    card_only: bool = False,
) -> str | None:
    """Publica el post con la tarjeta si la hay; si no, con la foto original
    (salvo `card_only`: lo automático solo sale con la tarjeta).

    Devuelve el texto que salió (para registrarlo y para la copia de WhatsApp)
    o None si no se pudo publicar. `entities_for` calcula las entidades del
    texto final (cambia según lleve o no las líneas de precio)."""
    reason = None
    if card:
        caption = caption_for(text, card_sent=True, data=data)
        deadline = time.monotonic() + CARD_SEND_BUDGET_SECONDS
        for attempt in range(CARD_SEND_RETRIES + 1):
            if bot.send_photo_bytes(card, chat_id=chat_id, caption=caption, entities=entities_for(caption),
                                    deadline=deadline):
                return caption
            if in_doubt(bot, automatic=card_only):
                logger.warning("Entrega de la tarjeta dudosa (%s); se da por enviada para no duplicar",
                               getattr(bot, "last_error", None))
                return caption
            wait = getattr(bot, "last_retry_after", None)
            if wait is None or attempt == CARD_SEND_RETRIES or not _has_room(deadline, wait):
                break
            logger.info("Fallo transitorio al enviar la tarjeta (%s); reintento en %.1f s",
                        getattr(bot, "last_error", None), wait)
            time.sleep(wait)
        reason = f"Telegram no aceptó la tarjeta: {getattr(bot, 'last_error', None) or 'error desconocido'}"
    elif image_url and data is not None and card_is_applicable(data) and get_settings().deal_card_enabled:
        reason = "no se pudo generar la tarjeta (foto del producto no disponible o ilegible)"
    if card_only:
        logger.warning("Post automático sin publicar: %s", reason or "sin tarjeta de oferta")
        return None
    caption = caption_for(text, card_sent=False, data=data)
    if bot.send_preformatted(text=caption, entities=entities_for(caption), image_url=image_url, chat_id=chat_id):
        if reason:
            logger.warning("Post publicado con la foto original en vez de la tarjeta: %s", reason)
        return caption
    if in_doubt(bot):
        logger.warning("Entrega del post dudosa (%s); se da por enviado para no duplicar",
                       getattr(bot, "last_error", None))
        return caption
    return None

