"""Chollos del dueño que vuelven a estar en oferta y salen por la cola automática
(ADR-033): los publicados que vuelven a bajar y los programados que no salieron."""

import math
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from app.core.discount import MIN_DISCOUNT
from app.modules.deal_autopilot.domain.rules import Offer, Rules

# Los días que ya pedía la revisión diaria para volver a proponer un producto.
RETURN_MIN_AGE = timedelta(days=10)
# No salen de ninguna búsqueda: ocupa el sitio de la suya.
RETURN_TARGET = "vuelve"
# El dueño ya los eligió una vez. Sin esto, uno del 10 % caducaría en una cola larga.
RETURN_BONUS = 40.0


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

    def applied_to(self, offer: Offer) -> Offer:
        """La oferta de ahora con las fotos, la marca y la fecha de fin de la ficha."""
        return replace(
            offer, brand=self.brand or offer.brand, image_url=self.image_url or offer.image_url,
            images=self.images or offer.images, ends_at=offer.ends_at or self.expires_at,
        )

    def applied_to_copy(self, copy: dict) -> dict:
        """El texto de Telegram es nuevo; lo que escribió el dueño para la web, no."""
        return {
            **copy,
            "title": self.title,
            "short": self.short_description or copy["short"],
            "long": self.description or copy["long"],
            "category_id": self.category_id,
            "subcategory_id": self.subcategory_id,
        }


def return_rules(rules: Rules) -> Rules:
    """Las de todos, salvo el mínimo: el de lo manual, que se mide con el porcentaje
    que se enseña (medio punto hacia arriba)."""
    shown = MIN_DISCOUNT - 0.5
    return replace(rules, min_discount=shown, min_discount_expensive=shown)


def return_window(repeat: timedelta) -> timedelta:
    """Días sin repetir: el plazo más largo de los dos."""
    return max(RETURN_MIN_AGE, repeat)


def return_score(offer: Offer) -> float:
    assert offer.price is not None and offer.previous_price is not None
    points = (offer.discount or 0.0) * 0.8 + min(14.0, 2.5 * math.log1p(offer.previous_price - offer.price))
    return round(points + RETURN_BONUS, 2)
