"""Convivencia de lo automático con las fichas del dueño y con lo programado a
mano (ADR-029).

Mientras una programación automática espera su hora, la ficha que reaprovecha no
se toca: los datos nuevos y la programación anterior esperan en `auto_data`. Se
aplican al publicar, o se devuelve todo si al final no sale."""

from datetime import datetime
from decimal import Decimal
from enum import Enum

from sqlalchemy import DateTime, Numeric, inspect

from app.modules.deals.application.deal_service import DealService
from app.modules.scheduled_deals.domain.models import ScheduledDeal, ScheduledDealStatus
from app.modules.scheduled_deals.infrastructure.repository import ScheduledDealRepository


def to_json(values: dict) -> dict:
    def plain(value):
        if isinstance(value, datetime):
            return value.isoformat()
        if isinstance(value, Enum):
            return value.value
        return str(value) if isinstance(value, Decimal) else value

    return {key: plain(value) for key, value in values.items()}


def snapshot(scheduled: ScheduledDeal) -> dict:
    """La fila completa, para poder volver a ponerla."""
    return to_json({attr.key: getattr(scheduled, attr.key) for attr in inspect(ScheduledDeal).column_attrs})


def _from_snapshot(values: dict) -> ScheduledDeal:
    columns = ScheduledDeal.__table__.columns

    def typed(name, value):
        if value is None:
            return None
        if isinstance(columns[name].type, DateTime):
            return datetime.fromisoformat(value)
        if isinstance(columns[name].type, Numeric):
            return Decimal(value)
        return ScheduledDealStatus(value) if name == "status" else value

    return ScheduledDeal(**{name: typed(name, value) for name, value in values.items()})


async def apply_auto_data(deal_service: DealService, scheduled: ScheduledDeal, **latest) -> None:
    """Pasa a la ficha reaprovechada los datos de la programación automática:
    ha salido, o el dueño la ha hecho suya. `latest`: lo que cambió desde entonces."""
    data = (scheduled.auto_data or {}).get("deal")
    scheduled.auto_data = None
    if data is None:
        return
    data = {**data, **latest}
    for field in ("expires_at", "scheduled_for"):
        if isinstance(data.get(field), str):
            data[field] = datetime.fromisoformat(data[field])
    await deal_service.create_deal(data, data.pop("created_by"), revive_id=scheduled.deal_id)


async def release_auto(repo: ScheduledDealRepository, deal_service: DealService, scheduled: ScheduledDeal) -> None:
    """Retira una programación automática que no va a salir, sin dejar rastro:
    el chollo nuevo se borra; el reaprovechado recupera su programación anterior."""
    deal_id, data = scheduled.deal_id, scheduled.auto_data or {}
    await repo.delete(scheduled)
    if data.get("deal") is None:
        await deal_service.delete_deal(deal_id)
    elif data.get("previous") is not None:
        await repo.create(_from_snapshot(data["previous"]))


class AutoScheduleCoordinator:
    def __init__(self, repo: ScheduledDealRepository, deal_service: DealService):
        self.repo = repo
        self.deal_service = deal_service

    async def lock(self) -> None:
        await self.repo.lock_schedule()

    async def give_way_to_manual(self, asin: str | None) -> str | None:
        """Devuelve el id del chollo que ha borrado al retirar la reserva, si
        era nuevo: quien programa a mano puede haberlo encontrado en el panel."""
        await self.lock()
        scheduled = await self.repo.pending_auto_by_asin(asin) if asin else None
        if scheduled is None:
            return None
        deleted = scheduled.deal_id if (scheduled.auto_data or {}).get("deal") is None else None
        await release_auto(self.repo, self.deal_service, scheduled)
        return deleted
