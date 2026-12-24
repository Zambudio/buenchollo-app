from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.deals.domain.models import Deal
from app.modules.facebook.domain.models import POST_ERROR, POST_PENDING, FacebookPost


class FacebookRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def add_post(self, post: FacebookPost) -> FacebookPost:
        self.session.add(post)
        await self.session.flush()
        return post

    async def queued_since(self, since: datetime) -> int:
        """Publicadas o en cola desde entonces (las fallidas no cuentan)."""
        rows = await self.session.execute(
            select(func.count()).select_from(FacebookPost).where(FacebookPost.created_at >= since, FacebookPost.status != POST_ERROR)
        )
        return rows.scalar_one()

    async def has_recent(self, deal_id: str | None, message: str, since: datetime) -> bool:
        """Ya hay una publicación (pendiente o hecha) de ese chollo desde `since` o, si
        no se conoce el chollo, con el mismo texto."""
        same = FacebookPost.deal_id == deal_id if deal_id else FacebookPost.message == message
        rows = await self.session.execute(
            select(FacebookPost.id).where(same, FacebookPost.status != POST_ERROR, FacebookPost.created_at >= since).limit(1)
        )
        return rows.first() is not None

    async def deal_expired(self, deal_id: str | None, now: datetime) -> bool:
        """Marcado `expired` o con `expires_at` ya pasado (aunque el job de caducidad
        aún no lo haya marcado)."""
        if deal_id is None:
            return False
        rows = await self.session.execute(
            select(Deal.id).where(Deal.id == deal_id, or_(Deal.status == "expired", Deal.expires_at <= now))
        )
        return rows.first() is not None

    async def pending_ids(self, limit: int = 10) -> list[str]:
        rows = await self.session.execute(
            select(FacebookPost.id)
            .where(FacebookPost.status == POST_PENDING)
            .order_by(FacebookPost.created_at)
            .limit(limit)
        )
        return [r[0] for r in rows]

    async def lock_pending(self, post_id: str) -> FacebookPost | None:
        """Bloquea la publicación (FOR UPDATE SKIP LOCKED) si sigue pendiente."""
        rows = await self.session.execute(
            select(FacebookPost)
            .where(FacebookPost.id == post_id, FacebookPost.status == POST_PENDING)
            .with_for_update(skip_locked=True)
        )
        return rows.scalar_one_or_none()

    async def counts(self) -> dict[str, int]:
        rows = await self.session.execute(select(FacebookPost.status, func.count()).group_by(FacebookPost.status))
        return {status: count for status, count in rows}

    async def recent(self, limit: int = 10) -> list[FacebookPost]:
        rows = await self.session.execute(select(FacebookPost).order_by(FacebookPost.created_at.desc()).limit(limit))
        return list(rows.scalars())
