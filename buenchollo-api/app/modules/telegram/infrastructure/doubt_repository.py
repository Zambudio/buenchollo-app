"""Publicaciones que no se sabe si salieron."""

from datetime import datetime, timedelta

from sqlalchemy import String, cast, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.deals.domain.models import Deal
from app.modules.telegram.domain.models import (
    DOUBT_CONFIRMED, DOUBT_NOT_SENT, DOUBT_PENDING, DOUBT_UNKNOWN, RELAY_OPEN, TelegramDoubt, TelegramRelay,
)
from app.modules.telegram.infrastructure.relay_repository import ABANDONED

MAX_SHOWN = 50
LOOK_BACK = timedelta(days=1)


class TelegramDoubtRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add(
        self, *, title: str, source: str, channel_kind: str, deal_id: str | None = None, relay_key: str | None = None,
    ) -> None:
        """Una por encargo, aunque lo apunten dos sitios."""
        await self.session.execute(insert(TelegramDoubt).values(
            title=title[:300], source=source, channel_kind=channel_kind, deal_id=deal_id, relay_key=relay_key,
        ).on_conflict_do_nothing(index_elements=["relay_key"]))

    async def pending(self) -> list[TelegramDoubt]:
        return await self._list(TelegramDoubt.status == DOUBT_PENDING)

    async def to_notify(self) -> list[TelegramDoubt]:
        return await self._list(
            TelegramDoubt.status.in_((DOUBT_NOT_SENT, DOUBT_UNKNOWN)), TelegramDoubt.notified_at.is_(None),
            TelegramDoubt.reviewed_at.is_(None),
        )

    async def to_review(self) -> list[TelegramDoubt]:
        return await self._list(TelegramDoubt.status != DOUBT_CONFIRMED, TelegramDoubt.reviewed_at.is_(None))

    async def _list(self, *conditions) -> list[TelegramDoubt]:
        result = await self.session.scalars(
            select(TelegramDoubt).where(*conditions).order_by(TelegramDoubt.created_at).limit(MAX_SHOWN)
        )
        return list(result)

    async def mark_reviewed(self, doubt_id: str, now: datetime) -> bool:
        result = await self.session.execute(
            update(TelegramDoubt).where(TelegramDoubt.id == doubt_id).values(reviewed_at=now)
        )
        return result.rowcount == 1

    async def relay(self, key: str | None) -> TelegramRelay | None:
        return await self.session.get(TelegramRelay, key) if key else None

    async def abandoned_panel_relays(self, before: datetime) -> list[tuple[TelegramRelay, Deal | None]]:
        """Envíos del panel que nadie terminó: el proceso cayó a mitad. Los programados
        los cierra su worker."""
        relays = await self.session.scalars(select(TelegramRelay).where(
            TelegramRelay.key.startswith("p-"), TelegramRelay.updated_at.between(before - LOOK_BACK, before),
            or_(TelegramRelay.state.in_(RELAY_OPEN), TelegramRelay.reason == ABANDONED),
            ~select(TelegramDoubt.id).where(TelegramDoubt.relay_key == TelegramRelay.key).exists(),
        ).limit(MAX_SHOWN).with_for_update(skip_locked=True))
        found = []
        for relay in list(relays):
            # El contenido es el id de la ficha, su enlace canónico o la huella del texto.
            deal = await self.session.scalar(select(Deal).where(
                or_(cast(Deal.id, String) == relay.content, Deal.canonical_url == relay.content)
            ).limit(1))
            found.append((relay, deal))
        return found
