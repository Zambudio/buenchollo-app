"""Qué hacer cuando un enlace nuevo apunta a un producto que ya tiene chollo."""
from typing import Literal

ExistingDealKind = Literal["scheduled", "published", "reusable"]


def classify_existing_deal(status: str, has_pending_schedule: bool) -> ExistingDealKind:
    """- `scheduled`: publicación pendiente; no se puede programar otra.
    - `published`: en la web; solo se vuelve a programar si el admin lo pide.
    - `reusable`: borrador o «Sin oferta»; se reaprovecha como si fuera nuevo.

    Una programación pendiente manda sobre el estado del chollo: las de solo
    Telegram dejan la ficha en borrador y las de un chollo publicado la dejan
    activa."""
    if has_pending_schedule or status == "scheduled":
        return "scheduled"
    if status == "active":
        return "published"
    return "reusable"
