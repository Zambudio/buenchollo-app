"""Borradores aparcados por el sistema (dominio puro, sin I/O).

Cuando el worker de programaciones cancela una publicación por subida de precio
o falta de stock/oferta, el chollo vuelve a borrador con `parked_reason`. La
revisión diaria los sigue consultando y, cuando el producto vuelve a estar
disponible, publica la ficha:

- si cumple las reglas de oferta (las mismas que reactivan un `expired` con ese
  motivo, `offer_rules`) → «Activo», y el canal Admin recibe el aviso con el
  anuncio para revisarlo (nunca se publica solo en el canal oficial);
- si no → «Sin oferta» (`expired`): ficha visible y encontrable, fuera de los
  listados de ofertas, y desde ahí la revisión diaria la reactiva como a
  cualquier otra.

Mientras siga sin stock o sin precio, se queda en borrador. Solo se publican
borradores aparcados por el sistema y con la ficha completa: un borrador manual
o incompleto nunca sale solo.
"""

from decimal import Decimal
from typing import Literal

from app.modules.catalog.domain.offer_rules import (
    Observation,
    OfferState,
    RulesConfig,
    end_reason,
    is_deal_again,
)

PARKED_REASONS = frozenset({"price_increase", "out_of_stock"})

ParkedDecision = Literal["activate", "no_offer", "none"]


def missing_fields(deal) -> list[str]:
    """Datos sin los que una ficha no puede publicarse sola."""
    missing = []
    for field in ("title", "slug", "affiliate_url", "category_id", "external_id"):
        value = getattr(deal, field, None)
        if value is None or (isinstance(value, str) and not value.strip()):
            missing.append(field)
    if not (getattr(deal, "image_url", None) or getattr(deal, "images", None)):
        missing.append("image")
    return missing


def is_eligible(deal) -> bool:
    """Borrador que la revisión diaria puede publicar: aparcado por el sistema
    por un motivo conocido y con todos los datos de la ficha."""
    return (
        getattr(deal, "status", None) == "draft"
        and getattr(deal, "parked_reason", None) in PARKED_REASONS
        and not missing_fields(deal)
    )


def decide_parked(
    parked_reason: str, offer_price: Decimal | None, previous_price: Decimal | None,
    obs: Observation, cfg: RulesConfig,
) -> tuple[ParkedDecision, str | None]:
    """Qué hacer con un borrador aparcado según lo que informa la tienda.

    Devuelve ("activate", "deal_again"), ("no_offer", motivo) o ("none", None)
    si el producto sigue sin stock, sin precio o retirado."""
    if not (obs.found and obs.in_stock) or obs.price is None:
        return ("none", None)
    parked = OfferState(
        status="expired", offer_end_reason=parked_reason,
        offer_price=offer_price, previous_price=previous_price,
    )
    if is_deal_again(parked, obs, cfg):
        return ("activate", "deal_again")
    as_active = OfferState(
        status="active", offer_end_reason=None, offer_price=offer_price, previous_price=previous_price,
    )
    return ("no_offer", end_reason(as_active, obs, cfg) or parked_reason)
