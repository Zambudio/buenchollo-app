from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.deals.domain.models import Deal
from app.modules.whatsapp.domain.models import POST_ERROR, POST_PENDING, POST_PUBLISHED, WhatsAppPost


class WhatsAppRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def add_post(self, post: WhatsAppPost) -> WhatsAppPost:
        self.session.add(post)
        await self.session.flush()
        return post

    async def queued_since(self, since: datetime) -> int:
        """Publicadas o en cola desde entonces (las fallidas no cuentan)."""
        rows = await self.session.execute(
            select(func.count()).select_from(WhatsAppPost).where(WhatsAppPost.created_at >= since, WhatsAppPost.status != POST_ERROR)
        )
        return rows.scalar_one()

    async def has_recent_for_deal(self, deal_id: str, since: datetime) -> bool:
        """Ya hay una publicación (pendiente o hecha) de ese chollo desde `since`:
        no se repite si sale en el canal principal y en el Admin."""
        rows = await self.session.execute(
            select(WhatsAppPost.id)
            .where(
                WhatsAppPost.deal_id == deal_id,
                WhatsAppPost.status != POST_ERROR,
                WhatsAppPost.created_at >= since,
            )
            .limit(1)
        )
        return rows.first() is not None

    async def has_recent_text(self, text: str, since: datetime) -> bool:
        """Mismo texto (pendiente o publicado) desde `since`: para lo que no es
        de un chollo concreto, como el resumen semanal."""
        rows = await self.session.execute(
            select(WhatsAppPost.id)
            .where(WhatsAppPost.text == text, WhatsAppPost.status != POST_ERROR, WhatsAppPost.created_at >= since)
            .limit(1)
        )
        return rows.first() is not None

    async def next_due(self, now: datetime) -> WhatsAppPost | None:
        """La pendiente más reciente que ya puede salir y cuyo chollo no ha
        caducado, bloqueada (SKIP LOCKED). Con cola acumulada sale primero lo
        último publicado en Telegram. La que lleva más de una hora a medias (la
        BD no deja cerrarla) va al final, para no frenar a las demás."""
        stuck = func.coalesce(WhatsAppPost.sending_at < now - timedelta(hours=1), False)
        rows = await self.session.execute(
            select(WhatsAppPost)
            .where(
                WhatsAppPost.status == POST_PENDING,
                or_(WhatsAppPost.not_before.is_(None), WhatsAppPost.not_before <= now),
                or_(WhatsAppPost.deal_id.is_(None), WhatsAppPost.deal_id.not_in(_expired_deal_ids(now)),
                    WhatsAppPost.sending_at.is_not(None)),
            )
            .order_by(stuck.asc(), WhatsAppPost.created_at.desc())
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        return rows.scalar_one_or_none()

    async def discard_expired(self, now: datetime, reason: str) -> list[tuple[str, str]]:
        """Pasa a `error` las pendientes cuyo chollo ya caducó, en una sola
        sentencia: (id, texto) de las descartadas. Si otra ejecución las está
        descartando a la vez, esta espera a su bloqueo y, al ver que ya no
        están pendientes, no las devuelve: cada una se descarta (y avisa) una vez."""
        rows = await self.session.execute(
            update(WhatsAppPost)
            .where(
                WhatsAppPost.status == POST_PENDING,
                WhatsAppPost.sending_at.is_(None),  # a medias: pudo salir, la cierra el publicador
                WhatsAppPost.deal_id.in_(_expired_deal_ids(now)),
            )
            .values(status=POST_ERROR, image=None, last_error=func.coalesce(WhatsAppPost.last_error, reason))
            .returning(WhatsAppPost.id, WhatsAppPost.text)
            .execution_options(synchronize_session=False)
        )
        return [(str(post_id), text) for post_id, text in rows]

    async def discard_older(self, before: datetime, reason: str) -> list[str]:
        """Pasa a `error` las pendientes encoladas antes de `before`; sus identificadores."""
        rows = await self.session.execute(
            update(WhatsAppPost)
            .where(
                WhatsAppPost.status == POST_PENDING,
                WhatsAppPost.sending_at.is_(None),  # a medias: pudo salir, la cierra el publicador
                WhatsAppPost.created_at < before,
            )
            .values(status=POST_ERROR, image=None, last_error=reason + func.coalesce(": " + WhatsAppPost.last_error, ""))
            .returning(WhatsAppPost.id)
            .execution_options(synchronize_session=False)
        )
        return [str(post_id) for post_id in rows.scalars()]

    async def last_published_at(self) -> datetime | None:
        rows = await self.session.execute(
            select(func.max(WhatsAppPost.published_at)).where(WhatsAppPost.status == POST_PUBLISHED)
        )
        return rows.scalar_one_or_none()

    async def published_since(self, since: datetime) -> int:
        rows = await self.session.execute(
            select(func.count()).where(WhatsAppPost.status == POST_PUBLISHED, WhatsAppPost.published_at >= since)
        )
        return int(rows.scalar_one() or 0)

    async def counts(self) -> dict[str, int]:
        rows = await self.session.execute(select(WhatsAppPost.status, func.count()).group_by(WhatsAppPost.status))
        return {status: count for status, count in rows}

    async def recent(self, limit: int = 10, *, status: str | None = None) -> list[WhatsAppPost]:
        query = select(WhatsAppPost).order_by(WhatsAppPost.created_at.desc()).limit(limit)
        rows = await self.session.execute(query.where(WhatsAppPost.status == status) if status else query)
        return list(rows.scalars())


def _expired_deal_ids(now: datetime):
    """Chollos caducados: marcados `expired` o con `expires_at` ya pasado
    (aunque el job de caducidad aún no los haya marcado)."""
    return select(Deal.id).where(or_(Deal.status == "expired", Deal.expires_at <= now))
