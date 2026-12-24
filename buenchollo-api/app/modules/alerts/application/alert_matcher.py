import logging
from app.modules.alerts.domain.models import Alert
from app.modules.alerts.infrastructure.repository import AlertRepository
from app.modules.deals.domain.models import Deal
from app.modules.notifications.infrastructure.repository import NotificationRepository

logger = logging.getLogger(__name__)


class AlertMatcher:
    def __init__(self, alerts: AlertRepository, notifications: NotificationRepository):
        self.alerts = alerts
        self.notifications = notifications

    async def notify_matching_alerts(self, deal: Deal) -> int:
        """Un aviso por persona y chollo, aunque coincidan varias de sus alertas o el
        chollo se vuelva a publicar. Devuelve cuántos ha creado."""
        if deal.status != "active":
            return 0

        matches = await self.alerts.get_matching_for_deal(deal)
        if not matches:
            return 0
        await self.alerts.lock_deal(deal.id)  # otro proceso puede estar avisando del mismo
        notified = await self.notifications.notified_user_ids(deal.id)
        pending = [alert for alert in matches if alert.user_id not in notified]
        if not pending:
            return 0
        by_user: dict[str, Alert] = {}
        for alert in pending:
            by_user.setdefault(alert.user_id, alert)

        await self.notifications.create_many(
            [
                {
                    "user_id": alert.user_id,
                    "type": "alert_match",
                    "title": f"Radar activado: {alert.name}",
                    "body": f"Nuevo chollo: {deal.title}",
                    "link_url": f"/chollo/{deal.slug}",
                    "deal_id": deal.id,
                    "alert_id": alert.id,
                }
                for alert in by_user.values()
            ]
        )
        await self.alerts.mark_triggered(pending)
        logger.info("Alertas: %d notificacion(es) creadas para deal_id=%s", len(by_user), deal.id)
        return len(by_user)
