"""Encargos de publicación en el canal principal. Cada paso se confirma por su
cuenta antes de la acción externa: por eso abre su propia sesión en cada uno."""

from collections.abc import Callable, Iterable
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.telegram.domain.exceptions import TelegramAlreadyPublished, TelegramPublicationInProgress
from app.modules.telegram.domain.models import (
    RELAY_BOT, RELAY_CALLING, RELAY_DOUBTFUL, RELAY_FAILED, RELAY_OPEN, RELAY_SENT, TelegramRelay,
)

# Ningún envío dura tanto: un encargo en curso más antiguo es de un proceso que cayó.
ABANDONED_AFTER = timedelta(minutes=10)
ABANDONED = "el proceso cayó a mitad"
REPEAT_WINDOW = timedelta(minutes=10)
# Una duda sin resolver cuenta como «puede que haya salido» durante más tiempo.
DOUBT_WINDOW = timedelta(days=1)
# El mensajero puede volver a publicar un dudoso hasta 5 min después de recibirlo
# (`REPEAT_SECONDS` en su relevo.py). Con margen de sobra: hasta entonces, nadie más.
RETRY_POSSIBLE = timedelta(minutes=10)
MAX_ATTEMPTS = 20


def _now() -> datetime:
    return datetime.now(timezone.utc)


class TelegramRelayRepository:
    def __init__(self, open_session: Callable[[], AsyncSession]) -> None:
        self._open_session = open_session

    async def open(
        self, key: str, *, channel_id: str, content: str, service_base: str | None, confirmed: bool = False,
    ) -> str:
        """Reserva la publicación y devuelve su clave definitiva. Lanza si ya se está
        publicando lo mismo, si el mensajero aún puede repetirlo o si acaba de salir (esto
        último, salvo `confirmed`)."""
        async with self._open_session() as session:
            attempt_key = key
            for attempt in range(2, MAX_ATTEMPTS + 2):
                created = await session.scalar(
                    insert(TelegramRelay).values(
                        key=attempt_key, channel_id=channel_id, content=content, service_base=service_base,
                        state=RELAY_CALLING if service_base else RELAY_BOT, created_at=_now(), updated_at=_now(),
                    ).on_conflict_do_nothing().returning(TelegramRelay.key)
                )
                await session.commit()
                if created:
                    # Después de reservar: lo que hubiera en curso ya es final y se ve aquí.
                    if await self._may_be_retried(session, channel_id, content):
                        await self._set(session, attempt_key, RELAY_OPEN, state=RELAY_FAILED, reason="duda pendiente")
                        raise TelegramPublicationInProgress()
                    if not confirmed and await self._recent(session, attempt_key, channel_id, content):
                        await self._set(session, attempt_key, RELAY_OPEN, state=RELAY_FAILED, reason="repetida")
                        raise TelegramAlreadyPublished()
                    return attempt_key
                same_key = await session.get(TelegramRelay, attempt_key, populate_existing=True)
                blocker = same_key or await session.scalar(select(TelegramRelay).where(
                    TelegramRelay.channel_id == channel_id, TelegramRelay.content == content,
                    TelegramRelay.state.in_(RELAY_OPEN),
                ).execution_options(populate_existing=True))
                if blocker is None:
                    continue  # terminó entre medias
                if blocker.state in RELAY_OPEN:
                    if blocker.updated_at > _now() - ABANDONED_AFTER:
                        raise TelegramPublicationInProgress()
                    await self._abandon(session, blocker)
                if same_key is not None:
                    if same_key.state != RELAY_FAILED:
                        raise TelegramAlreadyPublished()
                    # Un encargo fallido es final: el reintento es otro.
                    attempt_key = f"{key}.{attempt}"
            raise TelegramPublicationInProgress()

    @staticmethod
    async def _may_be_retried(session: AsyncSession, channel_id: str, content: str) -> bool:
        return await session.scalar(select(TelegramRelay.key).where(
            TelegramRelay.channel_id == channel_id, TelegramRelay.content == content,
            TelegramRelay.state == RELAY_DOUBTFUL, TelegramRelay.service_base.is_not(None),
            TelegramRelay.created_at > _now() - RETRY_POSSIBLE,
        ).limit(1)) is not None

    @staticmethod
    async def _recent(session: AsyncSession, key: str, channel_id: str, content: str) -> bool:
        return await session.scalar(select(TelegramRelay.key).where(
            TelegramRelay.channel_id == channel_id, TelegramRelay.content == content, TelegramRelay.key != key,
            or_(
                and_(TelegramRelay.state == RELAY_SENT, TelegramRelay.updated_at > _now() - REPEAT_WINDOW),
                and_(TelegramRelay.state == RELAY_DOUBTFUL, TelegramRelay.updated_at > _now() - DOUBT_WINDOW),
            ),
        ).limit(1)) is not None

    @staticmethod
    async def _abandon(session: AsyncSession, relay: TelegramRelay) -> None:
        # Sin tocar `updated_at`: cuenta desde que se quedó a medias.
        await TelegramRelayRepository._set(
            session, relay.key, (relay.state,), state=RELAY_DOUBTFUL, reason=ABANDONED
        )
        await session.refresh(relay)

    @staticmethod
    async def _set(session: AsyncSession, key: str, before: Iterable[str], **values) -> bool:
        result = await session.execute(update(TelegramRelay).where(
            TelegramRelay.key == key, TelegramRelay.state.in_(before),
        ).values(**values).execution_options(synchronize_session=False))
        await session.commit()
        return result.rowcount == 1

    async def move(
        self, key: str, before: Iterable[str], after: str, *, message_id: int | None = None, reason: str | None = None,
    ) -> bool:
        """False si ya no estaba en `before`: entonces no se puede actuar."""
        values = {"service_base": None} if after == RELAY_BOT else {}
        async with self._open_session() as session:
            return await self._set(
                session, key, before, state=after, message_id=message_id, reason=(reason or "")[:200] or None,
                updated_at=_now(), **values,
            )
