"""Chollos del dueño que vuelven a estar en oferta y salen por la cola automática
(ADR-033): los publicados que vuelven a bajar y los programados que no salieron."""

import math
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from decimal import ROUND_DOWN, Decimal

from app.core.discount import MIN_DISCOUNT
from app.modules.deal_autopilot.domain.rules import ENDED, MAX_RISE, OWNER_REMOVED, Offer, Rules

CENT = Decimal("0.01")
# Los días que ya pedía la revisión diaria para volver a proponer un producto.
RETURN_MIN_AGE = timedelta(days=10)
# Lo que se insiste con uno que sigue en oferta y no llega a salir. Después, solo si baja otra vez.
RETURN_TRIES_FOR = timedelta(days=14)
# No salen de ninguna búsqueda: ocupa el sitio de la suya.
RETURN_TARGET = "vuelve"
# El mismo 10 % que a mano, medido con el porcentaje que se enseña (medio punto hacia arriba).
RETURN_MIN_DISCOUNT = MIN_DISCOUNT - 0.5
# El dueño ya los eligió una vez. Sin esto, uno del 10 % caducaría en una cola larga.
RETURN_BONUS = 40.0
# Lo que decidió el dueño. Cualquier otro descarte de uno que vuelve es pasajero: al
# vencer su plazo, la revisión lo devuelve a la cola si sigue en oferta.
FINAL_DISCARDS = (OWNER_REMOVED, ENDED)


@dataclass(frozen=True)
class Ficha:
    """Lo que se conserva de la ficha publicada al volver a sacarla."""

    title: str
    short_description: str | None
    description: str | None
    image_url: str | None
    images: tuple[str, ...]
    brand: str | None
    category_id: str | None
    subcategory_id: str | None
    shipping_info: str | None
    show_keepa_chart: bool
    expires_at: datetime | None
    coupon_code: str | None
    prices: tuple[Decimal, ...]  # los que ha tenido, de oferta y anteriores

    def applied_to(self, offer: Offer) -> Offer:
        """La oferta de ahora con las fotos y la marca de la ficha. Acaba cuando diga lo
        primero: Amazon o el dueño."""
        return replace(
            offer, brand=self.brand or offer.brand, image_url=self.image_url or offer.image_url,
            images=self.images or offer.images,
            ends_at=min((at for at in (offer.ends_at, self.expires_at) if at is not None), default=None),
        )


def return_rules(rules: Rules) -> Rules:
    """Las de todos, sin precio mínimo y con el descuento mínimo de lo manual."""
    return replace(
        rules, min_price=0.0, min_discount=RETURN_MIN_DISCOUNT, min_discount_expensive=RETURN_MIN_DISCOUNT
    )


def return_window(repeat: timedelta) -> timedelta:
    """Días sin repetir: el plazo más largo de los dos."""
    return max(RETURN_MIN_AGE, repeat)


def highest_price(price: Decimal, last_price: Decimal | None) -> Decimal:
    """Hasta cuánto puede subir sin dejar de salir: lo mismo que los demás y, si tuvo que
    bajar desde la última publicación, siempre por debajo de aquel precio."""
    highest = (price * Decimal(str(MAX_RISE))).quantize(CENT, rounding=ROUND_DOWN)
    return highest if last_price is None else min(highest, last_price - CENT)


def return_score(offer: Offer) -> float:
    assert offer.price is not None and offer.previous_price is not None
    points = (offer.discount or 0.0) * 0.8 + min(14.0, 2.5 * math.log1p(offer.previous_price - offer.price))
    return round(points + RETURN_BONUS, 2)
