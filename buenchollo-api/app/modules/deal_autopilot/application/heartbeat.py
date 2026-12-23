"""Vigilante en la API: avisa si el publicador, estando en marcha, deja de dar
señales (el scheduler se ha parado o se ha colgado)."""

import asyncio
import logging
from datetime import datetime, timezone

from app.modules.deal_autopilot.application.health import check_heartbeat
from app.modules.deal_autopilot.infrastructure.repository import AutopilotRepository

logger = logging.getLogger(__name__)

CHECK_INTERVAL_SECONDS = 300


async def _watch_forever(session_factory) -> None:
    while True:
        await asyncio.sleep(CHECK_INTERVAL_SECONDS)
        try:
            async with session_factory() as session:
                await check_heartbeat(AutopilotRepository(session), datetime.now(timezone.utc))
        except Exception:
            logger.exception("Fallo comprobando la publicación automática")


def start_autopilot_heartbeat(settings, session_factory) -> asyncio.Task | None:
    if session_factory is None or not settings.telegram_enabled:
        return None
    return asyncio.create_task(_watch_forever(session_factory), name="autopilot-heartbeat")
