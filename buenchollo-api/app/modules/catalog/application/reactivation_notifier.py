"""Qué se hace con un chollo que vuelve a estar en oferta o baja de precio tras la
revisión diaria: alertas de los usuarios y propuesta para la cola de publicación
automática (ADR-033). Aquí no se publica nada ni se escribe en Telegram.

Un chollo se propone como mucho una vez cada 7 días, salvo que el precio sea menor que
el de la última vez. Los días desde su última publicación y las reglas de precio los
mira la cola, detrás del puerto `ReturnQueue`.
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
        queued = 0
        for event in events:
            deal = await self.deal_repo.get_by_id(event.deal_id)
            if deal is None or deal.status != "active":
                continue
            if not should_notify(deal.admin_notified_at, deal.admin_notified_price, deal.current_price, now):
                continue
            await self.matcher.notify_matching_alerts(deal)
            if getattr(deal, "source", None) == "auto":
                continue  # lo automático ya vuelve por la búsqueda, con sus reglas
            if await self.queue.propose(deal, now):
                # Las columnas conservan el nombre de cuando se avisaba a Admin.
                deal.admin_notified_at = now
                deal.admin_notified_price = deal.current_price
                queued += 1
        await self.queue.keep_alive(now)
        return queued
