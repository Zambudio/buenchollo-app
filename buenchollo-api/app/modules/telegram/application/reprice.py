"""Corrige el precio de una publicación de Telegram ya enviada para volver a
publicarla: cambia solo las líneas de precio, ahorro y fecha de fin (con el
formato de `TelegramPostGenerator`) y respeta el resto del texto, aunque se
editara a mano en el panel."""

import re
from datetime import datetime
from decimal import Decimal

from app.modules.telegram.application.post_generator import _MONTHS_ES, _format_price_es, before_text, savings_line, strip_price_lines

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


# Lo que puede hablar del precio, sea cual sea la cifra. A propósito muy amplio: si
# salta sin motivo solo se rehace el texto; si se escapa algo, sale un dato viejo.
_ABOUT_PRICE = re.compile(
    r"[€$%٪％]|\beur|por\s*ciento|porcent|preci|descuent|\bdto|rebaj|ahorr|mitad|m[ií]nimo|barat|cuesta|\bvale\b", re.I
)
_URL = re.compile(r"https?://\S+")


def may_quote_old_price(
    text: str, *, old_price: Decimal, previous_price: Decimal | None, old_discount: int | None,
) -> bool:
    """¿Puede llevar el precio, el ahorro o el porcentaje de antes? Ante la duda, sí."""
    text = _URL.sub("", text)
    if _ABOUT_PRICE.search(text):
        return True
    amounts = [old_price, Decimal(old_discount or 0)]
    if previous_price is not None:
        amounts.append(previous_price - old_price)
    # También sueltas y redondeadas: «se queda en 70» por 69,99.
    numbers = {n for amount in amounts if amount > 0 for n in (int(amount), int(amount) + 1) if n}
    return any(re.search(rf"(?<!\d){_grouped(n)}(?!\d)", text) for n in numbers)


def _grouped(number: int) -> str:
    digits = str(number)
    return rf"{digits[:-3]}[.,\s]?{digits[-3:]}" if len(digits) > 3 else digits


def keep_after_price_change(
    text: str, *, old_price: Decimal, previous_price: Decimal | None, old_discount: int | None,
) -> str | None:
    """El texto escrito a mano, sin sus líneas de precio: van en la tarjeta y, si no sale,
    `deal_photo` las añade al día. None si no es seguro que el resto siga valiendo."""
    kept = strip_price_lines(text).strip()
    stale = may_quote_old_price(kept, old_price=old_price, previous_price=previous_price, old_discount=old_discount)
    return None if stale else kept or None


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
