from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from app.modules.notifications.domain.models import Notification


class NotificationRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_by_user(self, user_id: str, limit: int = 50) -> list[Notification]:
        result = await self.db.execute(
            select(Notification)
            .where(Notification.user_id == user_id, Notification.group_id.is_(None))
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

    async def notified_user_ids(self, deal_id: str) -> set[str]:
        """A quién se ha avisado ya de este chollo."""
        result = await self.db.execute(
            select(Notification.user_id).where(Notification.type == "alert_match", Notification.deal_id == deal_id)
        )
        return set(result.scalars())

    async def alert_counts(self, user_ids: list[str], start: datetime, end: datetime) -> dict[str, int]:
        """Cuántos avisos sueltos de alertas tiene cada uno entre esas horas."""
        result = await self.db.execute(
            select(Notification.user_id, func.count())
            .where(
                Notification.user_id.in_(user_ids), Notification.type == "alert_match",
                Notification.group_id.is_(None), Notification.created_at >= start, Notification.created_at < end,
            )
            .group_by(Notification.user_id)
        )
        return {user_id: count for user_id, count in result}

    async def alert_groups(self, user_ids: list[str], start: datetime, end: datetime) -> dict[str, Notification]:
        """El aviso agrupado de cada uno entre esas horas, si lo hay."""
        result = await self.db.execute(
            select(Notification).where(
                Notification.user_id.in_(user_ids), Notification.type == "alert_group",
                Notification.created_at >= start, Notification.created_at < end,
            )
        )
        return {group.user_id: group for group in result.scalars()}

    async def group_sizes(self, group_ids: list[str]) -> dict[str, int]:
        result = await self.db.execute(
            select(Notification.group_id, func.count())
            .where(Notification.group_id.in_(group_ids))
            .group_by(Notification.group_id)
        )
        return {group_id: count for group_id, count in result}

    async def grouped_deal_ids(self, user_id: str, group_id: str) -> list[str]:
        """Los chollos de un aviso agrupado de esa persona, el más reciente primero."""
        result = await self.db.execute(
            select(Notification.deal_id)
            .where(Notification.user_id == user_id, Notification.group_id == group_id)
            .order_by(Notification.created_at.desc(), Notification.id)
        )
        return list(result.scalars())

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
