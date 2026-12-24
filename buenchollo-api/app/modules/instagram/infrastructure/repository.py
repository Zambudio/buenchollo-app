from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.deals.domain.models import Deal
from app.modules.instagram.domain.models import POST_ERROR, POST_PENDING, InstagramAccount, InstagramPost


class InstagramRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    # ── Cola ────────────────────────────────────────────────────────────────

    async def add_post(self, post: InstagramPost) -> InstagramPost:
        self.session.add(post)
        await self.session.flush()
        return post

    async def queued_since(self, since: datetime) -> int:
        """Publicadas o en cola desde entonces (las fallidas no cuentan)."""
        rows = await self.session.execute(
            select(func.count()).select_from(InstagramPost).where(InstagramPost.created_at >= since, InstagramPost.status != POST_ERROR)
        )
        return rows.scalar_one()

    async def has_recent(self, deal_id: str | None, caption: str, since: datetime) -> bool:
        """Ya hay una publicación (pendiente o hecha) de ese chollo desde `since` o, si
        no se conoce el chollo, con el mismo texto."""
        same = InstagramPost.deal_id == deal_id if deal_id else InstagramPost.caption == caption
        rows = await self.session.execute(
            select(InstagramPost.id).where(same, InstagramPost.status != POST_ERROR, InstagramPost.created_at >= since).limit(1)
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
            select(InstagramPost.id)
            .where(InstagramPost.status == POST_PENDING)
            .order_by(InstagramPost.created_at)
            .limit(limit)
        )
        return [r[0] for r in rows]

    async def lock_pending(self, post_id: str) -> InstagramPost | None:
        """Bloquea la publicación (FOR UPDATE SKIP LOCKED) si sigue pendiente."""
        rows = await self.session.execute(
            select(InstagramPost)
            .where(InstagramPost.id == post_id, InstagramPost.status == POST_PENDING)
            .with_for_update(skip_locked=True)
        )
        return rows.scalar_one_or_none()

    async def pending_image(self, post_id: str, created_after: datetime) -> bytes | None:
        rows = await self.session.execute(
            select(InstagramPost.image).where(
                InstagramPost.id == post_id,
                InstagramPost.status == POST_PENDING,
                InstagramPost.created_at >= created_after,
            )
        )
        return rows.scalar_one_or_none()

    async def counts(self) -> dict[str, int]:
        rows = await self.session.execute(
            select(InstagramPost.status, func.count()).group_by(InstagramPost.status)
        )
        return {status: count for status, count in rows}

    async def recent(self, limit: int = 10) -> list[InstagramPost]:
        rows = await self.session.execute(
            select(InstagramPost).order_by(InstagramPost.created_at.desc()).limit(limit)
        )
        return list(rows.scalars())

    # ── Cuenta ──────────────────────────────────────────────────────────────

    async def account(self, *, for_update: bool = False) -> InstagramAccount | None:
        query = select(InstagramAccount).where(InstagramAccount.id == 1)
        if for_update:
            query = query.with_for_update()
        return (await self.session.execute(query)).scalar_one_or_none()

    async def save_account(self, account: InstagramAccount) -> InstagramAccount:
        self.session.add(account)
        await self.session.flush()
        return account
