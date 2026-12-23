"""Corrige el precio de una publicación de Telegram ya enviada para volver a
publicarla: cambia solo las líneas de precio, ahorro y fecha de fin (con el
formato de `TelegramPostGenerator`) y respeta el resto del texto, aunque se
editara a mano en el panel."""

import re
from datetime import datetime
from decimal import Decimal

from app.modules.telegram.application.post_generator import _MONTHS_ES, _format_price_es, before_text, savings_line

_PRICE = "💶"
_SAVINGS = "💰"
_ENDS = "⚠️ Finaliza el"


def reprice_publication_text(
    text: str,
    *,
    price: Decimal,
    previous_price: Decimal | None,
    discount_pct: int | None,
    expires_at: datetime | None,
    now: datetime,
    recommended: bool = False,
) -> str | None:
    """Devuelve el texto corregido, o None si no tiene el formato estándar (el
    llamante genera entonces una publicación nueva).

    Sin línea de precio (desde 2026-11-23 el precio va en la tarjeta de oferta)
    solo se corrige la fecha de fin; si el post sale sin tarjeta, `deal_photo`
    añade el precio actual."""
    lines = text.split("\n")
    index = next((i for i, line in enumerate(lines) if line.startswith(_PRICE)), None)
    if index is None:
        if not lines or not lines[0].startswith("🍄"):
            return None
        return _fix_ends(lines, expires_at, now)

    price_text = f"{_format_price_es(float(price))} €"
    if previous_price:
        lines[index] = f"{_PRICE} Precio: {price_text} {before_text(float(previous_price), recommended=recommended)}"
    else:
        lines[index] = f"{_PRICE} Precio: {price_text}"

    if index + 1 < len(lines) and lines[index + 1].startswith(_SAVINGS):
        del lines[index + 1]
    if previous_price and previous_price > price:
        lines.insert(index + 1, savings_line(float(previous_price - price), discount_pct, recommended=recommended))

    return _fix_ends(lines, expires_at, now)


def reprice_for_new_price(
    text: str, *, old_price: Decimal, price: Decimal, previous_price: Decimal | None, discount_pct: int | None,
    expires_at: datetime | None, now: datetime, recommended: bool = False,
) -> str | None:
    """Como `reprice_publication_text`, y además None si el precio viejo está escrito en
    otra parte del texto: así nunca sale un precio que ya no es."""
    repriced = reprice_publication_text(
        text.strip(), price=price, previous_price=previous_price, discount_pct=discount_pct, expires_at=expires_at,
        now=now, recommended=recommended,
    )
    if repriced is None:
        return None
    whole, _, cents = f"{old_price:.2f}".partition(".")
    decimals = "(?:[.,]00)?" if cents == "00" else f"[.,]{cents}"
    thousands = rf"{whole[:-3]}\.?{whole[-3:]}" if len(whole) > 3 else whole
    return None if re.search(rf"(?<![\d.,]){thousands}{decimals}\s*(?:€|eur)", repriced, re.I) else repriced


def _fix_ends(lines: list[str], expires_at: datetime | None, now: datetime) -> str:
    ends = next((i for i, line in enumerate(lines) if line.startswith(_ENDS)), None)
    if ends is not None:
        if expires_at is not None and expires_at > now:
            lines[ends] = f"{_ENDS} {expires_at.day} de {_MONTHS_ES[expires_at.month]}"
        else:
            del lines[ends]
            if ends < len(lines) and lines[ends] == "":
                del lines[ends]
    return "\n".join(lines)
