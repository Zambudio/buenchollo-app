"""Publicaciones que no se sabe si salieron (ADR-031): ninguna queda en silencio.

Se apuntan al enviar. Un job pregunta al mensajero, que lo mira en el canal y, si
falta, la publica una vez. Lo que aun así no salió o no se puede saber queda marcado
en el panel y se avisa en un solo mensaje privado. Aquí no se publica nada."""

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from app.core.channels import channel_kind
from app.core.config import Settings
from app.core.jobs import job_session
from app.modules.telegram.application.delivery import unconfirmed_notice
from app.modules.telegram.application.relay_watch import private_chat
from app.modules.telegram.domain.models import (
    DOUBT_CONFIRMED, DOUBT_NOT_SENT, DOUBT_UNKNOWN, RELAY_DOUBTFUL, RELAY_FAILED, RELAY_SENT, TelegramDoubt,
)
from app.modules.telegram.infrastructure.doubt_repository import TelegramDoubtRepository
from app.modules.telegram.infrastructure.relay_client import DOUBTFUL, LOST, REJECTED, SENT, RelayClient
from app.modules.telegram.infrastructure.relay_repository import ABANDONED, ABANDONED_AFTER
from app.modules.telegram.infrastructure.telegram_bot import TelegramBot

logger = logging.getLogger(__name__)

# El mensajero lo resuelve o se rinde antes (15 min).
WAIT = timedelta(minutes=20)
# Un aviso no espera más que esto a que se resuelvan las demás para ir juntas.
GROUP_WAIT = timedelta(minutes=30)
# Dos listas de títulos caben así en un mensaje de Telegram.
MAX_LISTED = 10


async def record_doubt(session, bot, admin_chat: str | None, *, title: str, **doubt) -> None:
    """El post ya se ha intentado enviar: nunca lanza. Si no se puede apuntar, avisa ya."""
    try:
        async with session.begin_nested():
            await TelegramDoubtRepository(session).add(title=title, **doubt)
    except Exception:
        logger.exception("No se pudo apuntar una publicación dudosa de Telegram")
        if admin_chat:
            await asyncio.to_thread(bot.send_admin_notification, unconfirmed_notice(title), chat_id=admin_chat)


def notice(doubts: list[TelegramDoubt]) -> str:
    lines = ["⚠️ Chollos de Telegram que conviene mirar"]
    for status, heading in (
        (DOUBT_NOT_SENT, "No han salido:"), (DOUBT_UNKNOWN, "No se ha podido saber si salieron:"),
    ):
        titles = [d.title for d in doubts if d.status == status]
        if titles:
            lines += ["", heading, *(f"• {title[:120]}" for title in titles[:MAX_LISTED])]
            if len(titles) > MAX_LISTED:
                lines.append(f"… y {len(titles) - MAX_LISTED} más")
    return "\n".join([*lines, "", "No se repiten solos. También están marcados en el panel de administración."])


class DoubtResolver:
    def __init__(
        self, session, settings: Settings, client: RelayClient, bot: TelegramBot, now: datetime | None = None,
    ) -> None:
        self._session, self._settings, self._client, self._bot = session, settings, client, bot
        self._repo = TelegramDoubtRepository(session)
        self._now = now or datetime.now(timezone.utc)

    async def run(self) -> None:
        await self._adopt_abandoned()
        for doubt in await self._repo.pending():
            doubt.status = await self._outcome(doubt) or doubt.status
            await self._session.commit()
        await self._notify()

    async def _adopt_abandoned(self) -> None:
        for relay, deal in await self._repo.abandoned_panel_relays(self._now - ABANDONED_AFTER):
            await self._repo.add(
                title=deal.title if deal else "Una publicación del panel", source="panel",
                channel_kind=channel_kind(relay.channel_id, self._settings) or "other", deal_id=deal.id if deal else None,
                relay_key=relay.key,
            )
            relay.state, relay.reason = RELAY_DOUBTFUL, ABANDONED
        await self._session.commit()

    async def _outcome(self, doubt: TelegramDoubt) -> str | None:
        """None: todavía puede saberse."""
        relay = await self._repo.relay(doubt.relay_key)
        if relay is None:
            return DOUBT_UNKNOWN
        if relay.state in (RELAY_SENT, RELAY_FAILED):
            return DOUBT_CONFIRMED if relay.state == RELAY_SENT else DOUBT_NOT_SENT
        if relay.service_base is None:
            return DOUBT_UNKNOWN  # lo envió el bot, que no puede mirar el canal
        answer = await asyncio.to_thread(self._client.status, relay.key)
        if answer is not None and answer.state == SENT:
            relay.state, relay.message_id = RELAY_SENT, answer.message_id
            return DOUBT_CONFIRMED
        if answer is not None and answer.state in (LOST, REJECTED):
            relay.state, relay.reason = RELAY_FAILED, (answer.reason or "")[:200] or None
            return DOUBT_NOT_SENT
        gave_up = answer is not None and answer.state == DOUBTFUL and answer.final
        return DOUBT_UNKNOWN if gave_up or self._now - doubt.created_at > WAIT else None

    async def _notify(self) -> None:
        doubts = await self._repo.to_notify()
        if not doubts or (
            doubts[0].created_at > self._now - GROUP_WAIT and await self._repo.pending()
        ):
            return
        if not await asyncio.to_thread(self._send, notice(doubts)):
            return  # se reintenta en el siguiente paso
        for doubt in doubts:
            doubt.notified_at = self._now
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
