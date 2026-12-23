"""Los envíos que no se sabe si salieron o que no salieron: se leen y se cierran aquí."""

from datetime import datetime

from sqlalchemy import func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.telegram.domain.models import (
    RELAY_CALLING, RELAY_DOUBTFUL, RELAY_FAILED, RELAY_NOT_SENT, RELAY_OPEN, RELAY_SENT, RELAY_UNKNOWN, TelegramRelay,
)
from app.modules.telegram.infrastructure.relay_repository import RESOLVE_WITHIN

MAX_SHOWN = 50
_TO_TELL = (RELAY_NOT_SENT, RELAY_UNKNOWN)


class TelegramDoubtRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add(self, *, key: str, channel_id: str, content: str, title: str, source: str) -> None:
        """Un envío dudoso que nadie puede buscar en el canal. Si ya tiene su encargo, manda el encargo."""
        await self.session.execute(insert(TelegramRelay).values(
            key=key, channel_id=channel_id, content=content, title=title[:300], source=source, state=RELAY_UNKNOWN,
            closed_at=func.now(),
        ).on_conflict_do_nothing(index_elements=["key"]))

    async def close_interrupted(self, *, key: str, **relay) -> str:
        """Estado del encargo de un proceso que cayó. Lo que no salió, o no se sabe, se avisará."""
        await self.add(key=key, **relay)
        await self.session.execute(update(TelegramRelay).where(
            TelegramRelay.key == key, TelegramRelay.state == RELAY_FAILED,
        ).values(state=RELAY_NOT_SENT))
        return await self.session.scalar(select(TelegramRelay.state).where(TelegramRelay.key == key))

    async def confirm_sent(self, key: str) -> None:
        """Consta que salió: si su encargo quedó abierto, se cierra para no buscarlo ni avisar."""
        await self.session.execute(update(TelegramRelay).where(
            TelegramRelay.key == key, TelegramRelay.state.in_((*RELAY_OPEN, RELAY_UNKNOWN)),
        ).values(state=RELAY_SENT, closed_at=func.now()))

    async def to_look_for(self) -> list[str]:
        """Los que puede conocer el mensajero: dudosos, y los que dejó a medias un proceso que cayó."""
        return list(await self.session.scalars(select(TelegramRelay.key).where(or_(
            TelegramRelay.state == RELAY_DOUBTFUL,
            (TelegramRelay.state == RELAY_CALLING) & (TelegramRelay.created_at <= func.now() - RESOLVE_WITHIN),
        )).order_by(TelegramRelay.created_at).limit(MAX_SHOWN)))

    async def to_notify(self) -> list[TelegramRelay]:
        return await self._list(TelegramRelay.state.in_(_TO_TELL), TelegramRelay.notified_at.is_(None))

    async def to_review(self) -> list[TelegramRelay]:
        return await self._list(TelegramRelay.state.in_((*_TO_TELL, RELAY_DOUBTFUL)))

    async def _list(self, *conditions) -> list[TelegramRelay]:
        return list(await self.session.scalars(
            select(TelegramRelay).where(*conditions, TelegramRelay.reviewed_at.is_(None))
            .order_by(TelegramRelay.created_at).limit(MAX_SHOWN).execution_options(populate_existing=True)
        ))

    async def mark_reviewed(self, key: str, now: datetime) -> bool:
        """El dueño ya lo ha mirado: deja de frenar a los siguientes."""
        result = await self.session.execute(update(TelegramRelay).where(
            TelegramRelay.key == key, TelegramRelay.state.in_(_TO_TELL),
        ).values(reviewed_at=now))
        return result.rowcount == 1
