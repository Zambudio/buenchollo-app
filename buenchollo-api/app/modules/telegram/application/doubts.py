"""Publicaciones que no se sabe si salieron (ADR-031): ninguna queda en silencio.

Un job pregunta al mensajero, que las busca en el canal. Las que siguen sin saberse al
acabar el plazo quedan marcadas en el panel y se avisan en un solo mensaje privado.
Aquí no se publica ni se repite nada."""

import asyncio
import logging
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.jobs import job_session
from app.modules.telegram.application.delivery import unconfirmed_notice
from app.modules.telegram.application.relay_watch import private_chat
from app.modules.telegram.domain.models import (
    RELAY_NOT_SENT, RELAY_OPEN, RELAY_SENT, RELAY_UNKNOWN, WEEKLY_CONTENT, TelegramRelay,
)
from app.modules.telegram.infrastructure.doubt_repository import TelegramDoubtRepository
from app.modules.telegram.infrastructure.relay_client import REJECTED, SENT, RelayClient
from app.modules.telegram.infrastructure.relay_repository import TelegramRelayRepository, close_overdue
from app.modules.telegram.infrastructure.telegram_bot import TelegramBot

logger = logging.getLogger(__name__)

# Dos listas de títulos caben así en un mensaje de Telegram.
MAX_LISTED = 10


async def record_doubt(session, bot, admin_chat: str | None, *, title: str, **doubt) -> None:
    """Lo que envió el bot sin encargo. Nunca lanza: si no se puede apuntar, avisa ya."""
    try:
        async with session.begin_nested():
            await TelegramDoubtRepository(session).add(title=title, **doubt)
    except Exception:
        logger.exception("No se pudo apuntar una publicación dudosa de Telegram")
        if admin_chat:
            await asyncio.to_thread(bot.send_admin_notification, unconfirmed_notice(title), chat_id=admin_chat)


def notice(doubts: list[TelegramRelay]) -> str:
    lines = ["⚠️ Chollos de Telegram que conviene mirar"]
    for state, heading in (
        (RELAY_NOT_SENT, "No han salido:"), (RELAY_UNKNOWN, "No se ha podido saber si salieron:"),
    ):
        titles = [d.title for d in doubts if d.state == state]
        if titles:
            lines += ["", heading, *(f"• {title[:120]}" for title in titles[:MAX_LISTED])]
            if len(titles) > MAX_LISTED:
                lines.append(f"… y {len(titles) - MAX_LISTED} más")
    lines += ["", "No se repiten solos. También están marcados en el panel de administración."]
    if any(d.state == RELAY_NOT_SENT and d.content.startswith(WEEKLY_CONTENT) for d in doubts):
        lines.append("El resumen semanal sí se reintenta esa misma noche, si le quedan intentos.")
    return "\n".join(lines)


class DoubtResolver:
    def __init__(self, session, settings: Settings, client: RelayClient, bot: TelegramBot) -> None:
        self._session, self._settings, self._client, self._bot = session, settings, client, bot
        self._repo = TelegramDoubtRepository(session)
        self._relays = TelegramRelayRepository(lambda: AsyncSession(bind=session.bind, expire_on_commit=False))

    async def run(self) -> None:
        for key in await self._repo.to_look_for():
            await self._session.commit()  # sin transacción abierta mientras contesta
            answer = await asyncio.to_thread(self._client.status, key)
            if answer is not None and answer.state in (SENT, REJECTED):
                await self._relays.move(
                    key, RELAY_OPEN, RELAY_SENT if answer.state == SENT else RELAY_NOT_SENT,
                    message_id=answer.message_id, reason=answer.reason,
                )
        await close_overdue(self._session)
        await self._session.commit()
        await self._notify()

    async def _notify(self) -> None:
        doubts = await self._repo.to_notify()
        if not doubts or not await asyncio.to_thread(self._send, notice(doubts)):
            return  # si no ha llegado, se reintenta en el siguiente paso
        for doubt in doubts:
            doubt.notified_at = datetime.now(timezone.utc)
        await self._session.commit()

    def _send(self, text: str) -> bool:
        """En privado; al grupo de administración solo si no hay otra forma de que se sepa."""
        health = None if self._settings.telegram_ops_chat_id else self._client.health()
        chats = (private_chat(self._settings, health and health.owner_id), self._settings.telegram_admin_channel_id)
        return any(self._bot.send_admin_notification(text, chat_id=chat) for chat in chats if chat)


async def _run(settings: Settings) -> None:
    async with job_session(settings) as session:
        await DoubtResolver(
            session, settings, RelayClient(settings.telegram_relay_url, settings.telegram_relay_token),
            TelegramBot(settings.telegram_bot_token),
        ).run()


def run_doubt_check(settings: Settings) -> None:
    if not settings.database_url or not settings.telegram_bot_token:
        return
    try:
        asyncio.run(_run(settings))
    except Exception:
        logger.exception("Fallo revisando las publicaciones dudosas de Telegram")
