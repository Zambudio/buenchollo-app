import logging
import uuid
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from app.core.jobs import SCHEDULER_TIMEZONE
from app.modules.alerts.domain.models import Alert
from app.modules.alerts.infrastructure.repository import AlertRepository
from app.modules.deals.domain.models import Deal
from app.modules.notifications.infrastructure.repository import NotificationRepository

logger = logging.getLogger(__name__)

# Avisos sueltos por persona y día; los demás van en uno agrupado (ADR-035).
MAX_SINGLE_PER_DAY = 3


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _madrid_day(now: datetime) -> tuple[datetime, datetime]:
    """Principio y fin del día natural de Madrid en el que cae `now`."""
    start = now.astimezone(ZoneInfo(SCHEDULER_TIMEZONE)).replace(hour=0, minute=0, second=0, microsecond=0)
    return start, start + timedelta(days=1)


class AlertMatcher:
    def __init__(self, alerts: AlertRepository, notifications: NotificationRepository):
        self.alerts = alerts
        self.notifications = notifications

    async def notify_matching_alerts(self, deal: Deal) -> int:
        """Un aviso por persona y chollo, aunque coincidan varias de sus alertas o el
        chollo se vuelva a publicar. Devuelve a cuántas personas ha avisado.

        Nunca lanza: un fallo al avisar no puede deshacer la publicación."""
        if deal.status != "active":
            return 0
        deal_id = deal.id
        try:
            async with self.alerts.savepoint():
                return await self._notify(deal)
        except Exception:
            logger.exception("No se pudieron avisar las alertas de deal_id=%s", deal_id)
            return 0

    async def _notify(self, deal: Deal) -> int:
        matches = await self.alerts.get_matching_for_deal(deal)
        if not matches:
            return 0
        await self.alerts.lock_notices()  # otro proceso puede estar avisando a los mismos
        notified = await self.notifications.notified_user_ids(deal.id)
        pending = [alert for alert in matches if alert.user_id not in notified]
        if not pending:
            return 0
        by_user: dict[str, Alert] = {}
        for alert in pending:
            by_user.setdefault(alert.user_id, alert)

        now = _now()
        day = _madrid_day(now)
        singles = await self.notifications.alert_counts(list(by_user), *day)
        groups = await self.notifications.alert_groups(list(by_user), *day)
        rows, updated = [], []
        for user_id, alert in by_user.items():
            row = {
                "user_id": user_id,
                "type": "alert_match",
                "title": f"Radar activado: {alert.name}",
                "body": f"Nuevo chollo: {deal.title}",
                "link_url": f"/chollo/{deal.slug}",
                "deal_id": deal.id,
                "alert_id": alert.id,
                "created_at": now,
            }
            if user_id in groups or singles.get(user_id, 0) >= MAX_SINGLE_PER_DAY:
                group = groups.get(user_id) or await self._open_group(user_id, now)
                # Consta como leído: el que cuenta como pendiente es el agrupado.
                row |= {"group_id": group.id, "is_read": True}
                updated.append(group)
            rows.append(row)
        await self.notifications.create_many(rows)
        await self._refresh_groups(updated, deal)
        await self.alerts.mark_triggered(pending)
        logger.info(
            "Alertas: %d persona(s) avisadas de deal_id=%s, %d en su agrupado", len(rows), deal.id, len(updated)
        )
        return len(rows)

    async def _open_group(self, user_id: str, now: datetime):
        group_id = str(uuid.uuid4())
        return await self.notifications.create({
            "id": group_id, "user_id": user_id, "type": "alert_group", "title": "",
            "link_url": f"/notificaciones/{group_id}", "created_at": now,
        })

    async def _refresh_groups(self, groups: list, deal: Deal) -> None:
        """No los vuelve a marcar como no leídos: sería otro aviso por cada chollo."""
        if not groups:
            return
        sizes = await self.notifications.group_sizes([group.id for group in groups])
        for group in groups:
            count = sizes[group.id]
            group.title = f"{count} {'chollo' if count == 1 else 'chollos'} más de tus alertas"
            group.body = f"Último: {deal.title}"
