"""Autorrelleno: qué hacer si el ASIN ya tiene un chollo (antes de gastar en Amazon e IA)."""
from datetime import datetime
from typing import Any, Protocol

from app.modules.deals.domain.duplicates import classify_existing_deal
from app.modules.deals.domain.exceptions import DuplicateDealError


class DealLookup(Protocol):
    async def find_by_external_id(self, external_id: str, *, exclude_id: str | None = None) -> Any: ...


class ScheduleLookup(Protocol):
    async def get_by_deal_id(self, deal_id: str) -> Any: ...


async def resolve_existing_deal(
    asin: str,
    deals: DealLookup,
    schedules: ScheduleLookup,
    *,
    reuse_published: bool = False,
) -> str | None:
    """Id del chollo que la nueva programación debe reaprovechar (None si no hay).

    Lanza `DuplicateDealError` con su estado y fechas si está programado (nunca
    se programa dos veces) o publicado y el admin aún no ha pedido programarlo
    de nuevo. Borradores y «Sin oferta» se reaprovechan sin avisar."""
    existing = await deals.find_by_external_id(asin)
    if existing is None:
        return None
    schedule = await schedules.get_by_deal_id(existing.id)
    pending_at: datetime | None = None
    if schedule is not None and schedule.status == "programado":
        pending_at = schedule.scheduled_at
    state = classify_existing_deal(existing.status, pending_at is not None)
    if state == "scheduled" or (state == "published" and not reuse_published):
        raise DuplicateDealError(
            existing.id,
            existing.slug,
            existing.title,
            state=state,
            scheduled_at=pending_at or existing.scheduled_for,
            published_at=existing.published_at,
        )
    return existing.id
