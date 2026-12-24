"""Suscriptor de `DealPublished`: avisa en la web a quien tiene una alerta que coincide
(ADR-034). Registrado en `app.core.bootstrap`."""

from app.core.events import DealPublished
from app.modules.alerts.application.alert_matcher import AlertMatcher
from app.modules.alerts.infrastructure.repository import AlertRepository
from app.modules.deals.infrastructure.repository import DealRepository
from app.modules.notifications.infrastructure.repository import NotificationRepository


async def on_deal_published(event: DealPublished) -> None:
    session = event.session
    # Un fallo aquí no puede deshacer la publicación, que ya ha salido.
    async with session.begin_nested():
        deal = await DealRepository(session).get_by_id(event.deal_id)
        if deal is not None:
            await AlertMatcher(AlertRepository(session), NotificationRepository(session)).notify_matching_alerts(deal)
