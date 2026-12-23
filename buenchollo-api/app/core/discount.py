"""El porcentaje de descuento que ve la gente, y el mínimo para publicar un chollo manual
o para que la revisión diaria lo devuelva a la web (regla del dueño, 2026-12-23). Los automáticos tienen el suyo, más alto."""

from decimal import ROUND_HALF_UP, Decimal

from app.core.exceptions import ValidationError

MIN_DISCOUNT = 10

Price = Decimal | float | None


class DiscountTooLow(ValidationError):
    def __init__(self, discount: int) -> None:
        super().__init__(
            f"No se publica: el descuento es del {discount} % y el mínimo es el {MIN_DISCOUNT} %. "
            "Revisa el precio y el precio anterior"
        )


def shown_discount(price: Price, previous: Price) -> int:
    """El porcentaje entero que se enseña, con el medio punto hacia arriba; 0 si no hay
    rebaja o falta algún precio."""
    if not price or not previous or previous <= price:
        return 0
    now, before = Decimal(str(price)), Decimal(str(previous))
    return int(((before - now) / before * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def ensure_discount(price: Price, previous: Price) -> None:
    """Sin precio anterior no hay descuento que medir: pasa, y nadie anuncia una rebaja."""
    if not price or not previous:
        return
    discount = shown_discount(price, previous)
    if discount < MIN_DISCOUNT:
        raise DiscountTooLow(discount)
