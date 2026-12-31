"""Qué se hace con un chollo que vuelve a estar en oferta o baja de precio tras la
revisión diaria: alertas de los usuarios y propuesta para la cola de publicación
automática (ADR-033). Aquí no se publica nada ni se escribe en Telegram.

Las alertas de un chollo se miran como mucho una vez cada 7 días, salvo que el precio sea
menor que el de la última vez. Los días desde su última publicación y las reglas de
precio los mira la cola, detrás del puerto `ReturnQueue`.
"""

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Protocol

logger = logging.getLogger(__name__)

COOLDOWN = timedelta(days=7)
_NOTIFIABLE = ("reactivated", "price_dropped", "draft_activated")


@dataclass(frozen=True)
class OfferEvent:
    deal_id: str
    kind: str  # reactivated | price_dropped | draft_activated


class ReturnQueue(Protocol):
    """La cola de publicación automática; la pone `deal_autopilot`."""

    async def propose(self, deal, now: datetime) -> bool:
        """True si el chollo ha entrado en la cola. Nunca lanza."""
        ...

    async def propose_dated(self, deals: list, now: datetime) -> list:
        """De los que vuelven tras terminar por fecha, los mejores hasta el tope del día.
        Devuelve los que han entrado; los demás se quedan solo en la web. Nunca lanza."""
        ...

    async def pending(self, now: datetime) -> list[str]:
        """Los que volvieron otra noche, siguen en oferta y aún no han entrado."""
        ...

    async def keep_alive(self, now: datetime) -> None:
        """Renueva los que ya esperaban y siguen en oferta."""
        ...


def should_notify(
    notified_at: datetime | None, notified_price: Decimal | None, price: Decimal, now: datetime
) -> bool:
    if notified_at is None or notified_price is None:
        return True
    if now - notified_at >= COOLDOWN:
        return True
    return Decimal(str(price)) < Decimal(str(notified_price))


def notifiable_events(run) -> list[OfferEvent]:
    return [
        OfferEvent(item.deal_id_snapshot, item.transition) for item in run.items if item.transition in _NOTIFIABLE
    ]


class ReactivationNotifier:
    def __init__(self, matcher, deal_repo, queue: ReturnQueue):
        self.matcher = matcher
        self.deal_repo = deal_repo
        self.queue = queue

    async def notify(self, events: list[OfferEvent], now: datetime) -> int:
        """Devuelve cuántos han entrado en la cola."""
        entered, dated, to_alert = [], [], []
        kinds = {event.deal_id: event.kind for event in events}
        changed = [event.deal_id for event in events]
        for deal_id in dict.fromkeys([*changed, *await self.queue.pending(now)]):
            deal = await self.deal_repo.get_by_id(deal_id)
            if deal is None or deal.status != "active":
                continue
            if deal_id in changed and should_notify(
                deal.admin_notified_at, deal.admin_notified_price, deal.current_price, now
            ):
                to_alert.append(deal)
            if getattr(deal, "source", None) == "auto":
                continue  # lo automático ya vuelve por la búsqueda, con sus reglas
            if kinds.get(deal_id) == "reactivated" and getattr(deal, "web_only_since", None) is not None:
                dated.append(deal)
            elif await self.queue.propose(deal, now):
                entered.append(deal)
        if dated:
            entered += await self.queue.propose_dated(dated, now)
        for deal in entered:
            # Las columnas conservan el nombre de cuando se avisaba a Admin.
            deal.admin_notified_at = now
            deal.admin_notified_price = deal.current_price
        await self.queue.keep_alive(now)
        # Al final: el turno de los avisos se guarda hasta el commit (ADR-035).
        for deal in to_alert:
            await self._alert(deal)
        return len(entered)

    async def _alert(self, deal) -> None:
        """Un fallo con las alertas de uno no deja sin cola a los demás."""
        try:
            async with self.deal_repo.savepoint():
                await self.matcher.notify_matching_alerts(deal)
        except Exception:
            logger.exception("No se pudieron avisar las alertas de %s", deal.slug)
