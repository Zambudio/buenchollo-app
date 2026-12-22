"""Convivencia de lo programado a mano con lo automático (ADR-029).

Lo manual manda siempre: programar a mano un producto que el publicador
automático tenía reservado retira esa reserva en la misma transacción."""

from app.modules.deals.application.deal_service import DealService
from app.modules.scheduled_deals.domain.models import ScheduledDeal
from app.modules.scheduled_deals.infrastructure.repository import ScheduledDealRepository


async def release_auto(repo: ScheduledDealRepository, deal_service: DealService, scheduled: ScheduledDeal) -> None:
    """Retira una programación automática que no va a salir, sin dejar rastro:
    el chollo nuevo se borra y el reaprovechado vuelve a su estado anterior."""
    deal, deal_id, restore = scheduled.deal, scheduled.deal_id, scheduled.auto_restore
    await repo.delete(scheduled)
    if restore is None:
        await deal_service.delete_deal(deal_id)
        return
    deal.status = restore["status"]
    deal.offer_end_reason = restore.get("offer_end_reason")
    deal.scheduled_for = None
    await deal_service.repo.update(deal)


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
        deleted = scheduled.deal_id if scheduled.auto_restore is None else None
        await release_auto(self.repo, self.deal_service, scheduled)
        return deleted
