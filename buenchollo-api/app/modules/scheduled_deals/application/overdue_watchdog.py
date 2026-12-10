"""Aviso de programaciones atrasadas.

El 2026-12-10 el scheduler (`buenchollo-scheduler`) se quedó colgado y las
programaciones siguieron en «programado» durante horas sin ningún error. Este
vigilante corre en el proceso de la API, no en el scheduler (que es lo que
vigila): cada 5 min busca las que llevan más de 15 min de retraso y avisa una
sola vez por programación a un chat privado de Telegram (`TELEGRAM_OPS_CHAT_ID`).
Nunca al canal Admin: en producción es el canal público de chollos. Sin ese
chat, el aviso queda solo como warning en el log.
"""

import asyncio
import logging
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from app.core.jobs import SCHEDULER_TIMEZONE
from app.modules.scheduled_deals.infrastructure.repository import ScheduledDealRepository
from app.modules.telegram.infrastructure.telegram_bot import TelegramBot

logger = logging.getLogger(__name__)

OVERDUE_AFTER = timedelta(minutes=15)
CHECK_INTERVAL_SECONDS = 300
_MAX_LISTED = 10


class OverdueScheduleWatchdog:
    def __init__(self, session, repo, notify: Callable[[str], bool]):
        self.session = session
        self.repo = repo
        self.notify = notify

    async def check(self, now: datetime | None = None) -> int:
        """Avisa de las atrasadas aún no avisadas; devuelve cuántas. Si el aviso
        falla, no se marcan: se reintenta en la siguiente comprobación."""
        current = now or datetime.now(timezone.utc)
        overdue = await self.repo.claim_overdue(current - OVERDUE_AFTER, current)
        if not overdue:
            return 0
        if not await asyncio.to_thread(self.notify, _message(overdue)):
            await self.session.rollback()
            return 0
        await self.session.commit()
        logger.warning("Aviso de %d programación(es) atrasada(s) enviado", len(overdue))
        return len(overdue)


def _message(overdue) -> str:
    tz = ZoneInfo(SCHEDULER_TIMEZONE)
    count = len(overdue)
    head = (
        f"⚠️ Hay {count} publicaciones programadas" if count > 1 else "⚠️ Hay 1 publicación programada"
    ) + f" con más de {int(OVERDUE_AFTER.total_seconds() // 60)} min de retraso:"
    lines = [f"• {row.scheduled_at.astimezone(tz):%d/%m %H:%M} · {row.title}" for row in overdue[:_MAX_LISTED]]
    if count > _MAX_LISTED:
        lines.append(f"• … y {count - _MAX_LISTED} más")
    tail = "El scheduler (contenedor buenchollo-scheduler) puede estar parado o colgado."
    return "\n".join([head, *lines, "", tail])


def _notifier(settings) -> Callable[[str], bool]:
    """Al chat de operaciones si está configurado; si no, solo al log."""
    if settings.telegram_bot_token and settings.telegram_ops_chat_id:
        bot = TelegramBot(settings.telegram_bot_token)
        return lambda text: bot.send_admin_notification(text, chat_id=settings.telegram_ops_chat_id)

    def _log_only(text: str) -> bool:
        logger.warning("%s (sin TELEGRAM_OPS_CHAT_ID: aviso solo en el log)", text)
        return True

    return _log_only


async def _check_once(settings, session_factory) -> int:
    async with session_factory() as session:
        watchdog = OverdueScheduleWatchdog(session, ScheduledDealRepository(session), notify=_notifier(settings))
        return await watchdog.check()


async def _watch_forever(settings, session_factory) -> None:
    while True:
        try:
            await _check_once(settings, session_factory)
        except Exception:
            logger.exception("Fallo comprobando programaciones atrasadas")
        await asyncio.sleep(CHECK_INTERVAL_SECONDS)


def start_overdue_watchdog(settings, session_factory) -> asyncio.Task | None:
    """Arranca el vigilante en el event loop actual. No arranca sin BD ni con
    Telegram desactivado (local y tests: ahí no hay programaciones reales)."""
    if session_factory is None or not settings.telegram_enabled:
        return None
    return asyncio.create_task(_watch_forever(settings, session_factory), name="overdue-schedule-watchdog")
