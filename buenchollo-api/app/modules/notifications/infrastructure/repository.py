from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from app.modules.notifications.domain.models import Notification


class NotificationRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_by_user(self, user_id: str, limit: int = 50) -> list[Notification]:
        result = await self.db.execute(
            select(Notification)
            .where(Notification.user_id == user_id)
            .order_by(Notification.created_at.desc())
            .limit(limit)
        )
        return list(result.scalars().all())

    async def count_unread(self, user_id: str) -> int:
        result = await self.db.execute(
            select(func.count(Notification.id))
            .where(Notification.user_id == user_id, Notification.is_read.is_(False))
        )
        return result.scalar_one()

    async def notified_alert_ids(self, deal_id: str) -> set[str]:
        """Alertas que ya avisaron de este chollo."""
        result = await self.db.execute(
            select(Notification.alert_id).where(
                Notification.type == "alert_match",
                Notification.deal_id == deal_id,
                Notification.alert_id.is_not(None),
            )
        )
        return set(result.scalars())

    async def create(self, data: dict) -> Notification:
        notification = Notification(**data)
        self.db.add(notification)
        await self.db.flush()
        return notification

    async def create_many(self, rows: list[dict]) -> None:
        self.db.add_all([Notification(**row) for row in rows])
        await self.db.flush()

    async def mark_unread_as_read(self, user_id: str) -> int:
        result = await self.db.execute(
            update(Notification)
            .where(Notification.user_id == user_id, Notification.is_read.is_(False))
            .values(is_read=True)
        )
        await self.db.flush()
        return result.rowcount or 0

    async def mark_one_as_read(self, user_id: str, notification_id: str) -> int:
        result = await self.db.execute(
            update(Notification)
            .where(Notification.user_id == user_id, Notification.id == notification_id)
            .values(is_read=True)
        )
        await self.db.flush()
        return result.rowcount or 0
