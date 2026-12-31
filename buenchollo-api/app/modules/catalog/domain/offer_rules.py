"""Reglas del ciclo de vida de una oferta (dominio puro, sin I/O).

Una oferta ya no se borra: termina (`end`) o se reactiva (`reactivate`) según
lo que la tienda informa en la revisión diaria. Fin de oferta = las reglas que
ya aplicaba `PriceCheckHandler`. Reactivación, con histéresis según por qué
terminó (para no alternar terminar/reactivar cada día):

- subió de precio → solo si vuelve a su precio de oferta (`offer_price`);
- agotado / retirado → si vuelve con stock dentro de la tolerancia;
- dejó de estar rebajado → si la tienda vuelve a marcar descuento y el precio
  está dentro de la tolerancia;
- terminó por fecha → si la fecha la puso la tienda y está a su precio de oferta
  o por debajo. Una fecha escrita por una persona se respeta: no vuelve sola.

En todos los casos, el descuento que enseñaría la web tiene que llegar a
`MIN_DISCOUNT`, el mismo mínimo que al publicar a mano. Una oferta que ya está
activa no termina por no llegar.

El descuento que informa la tienda es frente a SU precio de referencia: por sí
solo no prueba que el precio haya vuelto a bajar (datos reales: un producto
que subió de 114,15 a 123,29 € seguía marcado con un 10 %).
"""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Literal
from zoneinfo import ZoneInfo

from app.core.discount import MIN_DISCOUNT, shown_discount
from app.modules.catalog.domain.models import AVAILABLE, NOT_FOUND, UNAVAILABLE

Decision = Literal["keep", "end", "reactivate", "drop", "none"]

DEFAULT_TOLERANCE_PERCENT = Decimal("10")
# Bajada mínima, frente al precio de la oferta, para volver a proponerlo.
DEFAULT_PRICE_DROP_PERCENT = 5

DATE_ENDED = "expired_date"
# Motivos de fin que la revisión diaria puede deshacer; por fecha, solo si la puso
# la tienda (`dated_by_hand`). Los manuales los decidió una persona: no vuelven solos.
REACTIVATABLE_REASONS = frozenset({"price_increase", "no_longer_deal", "out_of_stock", "not_found", DATE_ENDED})

_MADRID = ZoneInfo("Europe/Madrid")


def dated_by_hand(expires_at: datetime, source: str | None) -> bool:
    """Si la fecha de fin la escribió una persona. Al autorrellenar desde Amazon queda a
    las 23:59 de Madrid y en los automáticos no la toca nadie. Una escrita a mano justo
    a las 23:59 no se distingue de la de Amazon."""
    local = expires_at.astimezone(_MADRID)
    return source != "auto" and (local.hour, local.minute) != (23, 59)


@dataclass(frozen=True)
class Observation:
    """Lo que devolvió la tienda para un listing en una revisión correcta."""

    found: bool
    in_stock: bool
    price: Decimal | None
    reference_price: Decimal | None
    discount_percentage: int | None
    # Qué dice la tienda que es `reference_price` (`savingBasisType` de Amazon).
    reference_basis: str = ""


@dataclass(frozen=True)
class OfferState:
    status: str
    offer_end_reason: str | None
    offer_price: Decimal | None
    previous_price: Decimal | None
    expires_at: datetime | None = None
    # Quién puso `expires_at`: pasada, solo la escrita a mano impide que vuelva.
    expires_by_hand: bool = False
    # Precio con el que se propuso por última vez para publicarlo: una bajada se mide contra él (y
    # contra offer_price), sin mover offer_price, para no avisar dos veces de
    # la misma bajada ni terminar la oferta si vuelve a su precio normal.
    notified_price: Decimal | None = None


@dataclass(frozen=True)
class RulesConfig:
    tolerance_percent: Decimal = DEFAULT_TOLERANCE_PERCENT
    price_drop_percent: int = DEFAULT_PRICE_DROP_PERCENT


def rules_config_from(config: dict) -> RulesConfig:
    try:
        tolerance = Decimal(str(config.get("price_tolerance_percent", DEFAULT_TOLERANCE_PERCENT)))
        if not Decimal("0") <= tolerance <= Decimal("100"):
            tolerance = DEFAULT_TOLERANCE_PERCENT
    except (InvalidOperation, ValueError):
        tolerance = DEFAULT_TOLERANCE_PERCENT
    try:
        price_drop = int(config.get("price_drop_percent", DEFAULT_PRICE_DROP_PERCENT))
        if not 1 <= price_drop <= 90:
            price_drop = DEFAULT_PRICE_DROP_PERCENT
    except (TypeError, ValueError):
        price_drop = DEFAULT_PRICE_DROP_PERCENT
    return RulesConfig(tolerance, price_drop)


def availability_of(obs: Observation) -> str:
    if not obs.found:
        return NOT_FOUND
    return AVAILABLE if obs.in_stock else UNAVAILABLE


def decide(
    state: OfferState, obs: Observation, cfg: RulesConfig, now: datetime | None = None
) -> tuple[Decision, str | None]:
    if state.status == "active":
        reason = _end_reason(state, obs, cfg)
        if reason:
            return ("end", reason)
        if _dropped(state, obs, cfg):
            return ("drop", "price_drop")
        return ("keep", None)
    if state.status == "expired" and state.offer_end_reason in REACTIVATABLE_REASONS:
        if state.expires_by_hand and state.expires_at is not None and now is not None and state.expires_at <= now:
            return ("none", None)
        return ("reactivate", None) if _is_deal_again(state, obs, cfg) else ("none", None)
    return ("none", None)


def _end_reason(state: OfferState, obs: Observation, cfg: RulesConfig) -> str | None:
    if not obs.found:
        return "not_found"
    if not obs.in_stock:
        return "out_of_stock"
    if obs.price is None:
        return None
    if state.offer_price is not None:
        maximum = state.offer_price * (Decimal("1") + cfg.tolerance_percent / Decimal("100"))
        if obs.price > maximum:
            return "price_increase"
    if obs.discount_percentage is not None and obs.discount_percentage <= 0:
        return "no_longer_deal"
    if (
        state.previous_price is not None
        and state.offer_price is not None
        and state.previous_price > state.offer_price
        and obs.price >= state.previous_price
    ):
        return "no_longer_deal"
    return None


def _dropped(state: OfferState, obs: Observation, cfg: RulesConfig) -> bool:
    if state.offer_price is None or obs.price is None:
        return False
    reference = state.offer_price
    if state.notified_price is not None:
        reference = min(reference, state.notified_price)
    return is_drop(reference, obs.price, cfg)


def is_drop(before: Decimal, price: Decimal, cfg: RulesConfig) -> bool:
    """¿Ha bajado lo bastante para volver a proponerlo?"""
    return price <= before * (Decimal("1") - Decimal(cfg.price_drop_percent) / Decimal("100"))


def notified_after(notified: Decimal | None, price: Decimal, cfg: RulesConfig) -> Decimal | None:
    """El precio del último aviso, después de ver `price`. Si ha subido tanto que volver a
    aquel sería otra bajada, la siguiente se mide desde aquí: el aviso pudo no salir."""
    return price if notified is not None and is_drop(price, notified, cfg) else notified


def _is_deal_again(state: OfferState, obs: Observation, cfg: RulesConfig) -> bool:
    if not (obs.found and obs.in_stock) or obs.price is None:
        return False
    # El precio anterior que quedaría en la ficha; sin ninguno, vale lo que diga la tienda.
    previous = obs.reference_price or state.previous_price
    discount = shown_discount(obs.price, previous) if previous else obs.discount_percentage
    if discount is not None and discount < MIN_DISCOUNT:
        return False
    discounted = obs.discount_percentage is not None
    if state.offer_price is None:
        return discounted
    if _end_reason(state, obs, cfg) is not None:
        return False
    if obs.price <= state.offer_price:
        return True
    if state.offer_end_reason in ("price_increase", DATE_ENDED):
        return False
    within_tolerance = obs.price <= state.offer_price * (Decimal("1") + cfg.tolerance_percent / Decimal("100"))
    if not within_tolerance:
        return False
    return discounted if state.offer_end_reason == "no_longer_deal" else True


# Públicas para las reglas de los borradores aparcados (`parked_drafts`): un
# borrador aparcado se evalúa como una oferta terminada con ese motivo.
end_reason = _end_reason
is_deal_again = _is_deal_again
