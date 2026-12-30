"""Envíos al canal principal. Cada paso se confirma por su cuenta antes de la acción
externa: por eso abre su propia sesión en cada uno."""

from collections.abc import Callable, Iterable
from datetime import datetime, timedelta

from sqlalchemy import and_, func, or_, select, true, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.telegram.domain.exceptions import (
    TelegramAlreadyPublished, TelegramPublicationInProgress, TelegramUnresolvedDoubt,
)
from app.modules.telegram.domain.models import (
    RELAY_FAILED, RELAY_NOT_SENT, RELAY_OPEN, RELAY_SENT, RELAY_UNKNOWN, TelegramRelay,
)

# Único plazo para saber cómo acabó un envío, desde que se abre. Ninguno dura tanto: uno
# en curso más antiguo es de un proceso que cayó.
RESOLVE_WITHIN = timedelta(minutes=10)
REPEAT_WINDOW = timedelta(minutes=10)


async def close_overdue(session: AsyncSession) -> None:
    """Lo que no se ha sabido a tiempo ya no se sabrá: estado final."""
    await session.execute(update(TelegramRelay).where(
        TelegramRelay.state.in_(RELAY_OPEN), TelegramRelay.created_at <= func.now() - RESOLVE_WITHIN,
    ).values(state=RELAY_UNKNOWN, closed_at=func.now()).execution_options(synchronize_session=False))


def _conflict(states: set[str]) -> TelegramAlreadyPublished | None:
    if RELAY_SENT in states:
        return TelegramAlreadyPublished()
    return TelegramUnresolvedDoubt() if RELAY_UNKNOWN in states else None


class TelegramRelayRepository:
    def __init__(self, open_session: Callable[[], AsyncSession]) -> None:
        self._open_session = open_session

    async def open(
        self, key: str, *, channel_id: str, content: str, title: str, source: str, state: str, confirmed: bool = False,
        doubts_since: datetime | None = None,
    ) -> str:
        """Reserva la publicación y devuelve su clave definitiva. Lanza si lo mismo se está
        publicando o comprobando y, salvo `confirmed`, si acaba de salir o quedó en duda
        (con `doubts_since`, solo si fue desde entonces)."""
        async with self._open_session() as session:
            await close_overdue(session)
            # Lo que no salió es final: el reintento lleva otra clave.
            failed = await session.scalar(select(func.count()).where(
                or_(TelegramRelay.key == key, TelegramRelay.key.startswith(f"{key}.", autoescape=True)),
                TelegramRelay.state.in_((RELAY_FAILED, RELAY_NOT_SENT)),
            ))
            key = f"{key}.{failed + 1}" if failed else key
            created = await session.scalar(insert(TelegramRelay).values(
                key=key, channel_id=channel_id, content=content, title=title[:300], source=source, state=state,
            ).on_conflict_do_nothing().returning(TelegramRelay.key))
            await session.commit()
            if not created:
                states = await session.scalars(select(TelegramRelay.state).where(TelegramRelay.key == key))
                raise _conflict(set(states)) or TelegramPublicationInProgress()
            if confirmed:
                return key
            # Después de reservar: lo que hubiera en curso ya es final y se ve aquí.
            conflict = _conflict(set(await session.scalars(select(TelegramRelay.state).where(
                TelegramRelay.channel_id == channel_id, TelegramRelay.content == content, TelegramRelay.key != key,
                or_(
                    and_(TelegramRelay.state == RELAY_SENT, TelegramRelay.closed_at > func.now() - REPEAT_WINDOW),
                    and_(
                        TelegramRelay.state == RELAY_UNKNOWN, TelegramRelay.reviewed_at.is_(None),
                        TelegramRelay.created_at >= doubts_since if doubts_since else true(),
                    ),
                ),
            ))))
            if conflict is None:
                return key
        # Una programada no tiene a nadie delante: se marca y se avisa.
        unseen = source == "scheduled" and isinstance(conflict, TelegramUnresolvedDoubt)
        await self.move(key, {state}, RELAY_NOT_SENT if unseen else RELAY_FAILED, reason=str(conflict))
        raise conflict

    async def attempts(self, channel_id: str, content: str) -> list[TelegramRelay]:
        """Cómo ha ido cada intento de publicar eso, el más antiguo primero."""
        async with self._open_session() as session:
            return list(await session.scalars(select(TelegramRelay).where(
                TelegramRelay.channel_id == channel_id, TelegramRelay.content == content,
            ).order_by(TelegramRelay.created_at)))

    async def claim_notice(self, key: str) -> bool:
        """True solo para el primero que va a avisar de ese encargo."""
        async with self._open_session() as session:
            result = await session.execute(update(TelegramRelay).where(
                TelegramRelay.key == key, TelegramRelay.notified_at.is_(None),
            ).values(notified_at=func.now()).execution_options(synchronize_session=False))
            await session.commit()
            return result.rowcount == 1

    async def move(
        self, key: str, before: Iterable[str], after: str, *, message_id: int | None = None, reason: str | None = None,
    ) -> bool:
        """False si ya no estaba en `before`: entonces no se puede actuar."""
        async with self._open_session() as session:
            result = await session.execute(update(TelegramRelay).where(
                TelegramRelay.key == key, TelegramRelay.state.in_(before),
            ).values(
                state=after, message_id=message_id, reason=(reason or "")[:200] or None,
                closed_at=None if after in RELAY_OPEN else func.now(),
            ).execution_options(synchronize_session=False))
            await session.commit()
            return result.rowcount == 1
