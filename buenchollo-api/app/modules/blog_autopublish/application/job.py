"""Job del scheduler (cada hora): mueve a «Publicados» lo ya publicado y, si
hoy toca según el calendario, prepara el artículo pendiente más antiguo y lo
programa para las 21:00 de Madrid."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, time, timedelta, timezone

from app.core import events
from app.core.config import Settings
from app.core.jobs import job_session
from app.modules.blog_autopublish.application.service import AutopublishService
from app.modules.blog_autopublish.domain.calendar import TIMEZONE, publish_at, publishes_today
from app.modules.blog_autopublish.domain.ports import ArticleSource, CutoutUnavailableError, ServiceUnavailableError

logger = logging.getLogger(__name__)

# Carpetas que se intentan en una pasada si las primeras se quedan en borrador.
MAX_ATTEMPTS_PER_RUN = 3
# Margen mínimo antes de las 21:00 para programar el artículo del día.
MIN_LEAD = timedelta(minutes=15)
# Con la IA o el quitafondos caídos, un aviso al empezar y un recordatorio al día, no uno por hora.
ALERT_INTERVAL = timedelta(hours=24)


async def _alert_down(service: AutopublishService, what: str, reason: str, now: datetime) -> None:
    if not await service.imports.claim_alert(what, reason, now, ALERT_INTERVAL):
        return
    await events.publish(events.AdminAlert(text=(
        f"🛑 Blog desde Drive: parado porque {what} no funciona.\n"
        f"• {reason}\n"
        "No se ha creado ningún borrador ni se ha gastado la cola. Lo reintento cada hora."
    )))


async def run_cycle(service: AutopublishService, source: ArticleSource, now: datetime) -> str:
    moved = await service.sync_published()
    local = now.astimezone(TIMEZONE)
    target = publish_at(local.date())
    if local > target - MIN_LEAD:
        return f"moved={moved} (ya es tarde para hoy)"
    day_start = datetime.combine(local.date(), time.min, tzinfo=TIMEZONE)
    if await service.imports.scheduled_between(day_start, day_start + timedelta(days=1)):
        return f"moved={moved} (hoy ya hay artículo)"

    known = await service.imports.known_folder_ids()
    folders = await asyncio.to_thread(source.list_pending_folders)
    eligible = sorted((f for f in folders if f.id not in known), key=lambda f: f.created_time)
    if not publishes_today(local.date(), len(eligible)):
        return f"moved={moved} pendientes={len(eligible)} (hoy no toca)"

    for folder in eligible[:MAX_ATTEMPTS_PER_RUN]:
        try:
            result = await service.import_folder(folder, target)
        except ServiceUnavailableError as exc:
            # La reserva ya está liberada: la carpeta sigue en la cola.
            what, reason = "la IA", str(exc)
            if isinstance(exc, CutoutUnavailableError):
                # Si siempre es la misma, el problema puede ser esa foto y no el servicio.
                what, reason = "el quitafondos", f"carpeta «{folder.name}», {exc}"
            await _alert_down(service, what, reason, now)
            return f"moved={moved} pendientes={len(eligible)} (parado: {what} no funciona, {reason})"
        if result.status == "busy":
            return f"moved={moved} (otra pasada está importando)"
        await service.imports.session.commit()
        if result.status in ("scheduled", "needs_review"):
            # Montado con la IA y el quitafondos: funcionan. «error» y «duplicate» no los usan.
            await service.imports.clear_alert()
        if result.status == "scheduled":
            return f"moved={moved} programado «{folder.name}» para {target.isoformat()}"
    return f"moved={moved} pendientes={len(eligible)} (sin artículo completo hoy)"


async def _run(settings: Settings) -> None:
    from app.modules.blog_autopublish.infrastructure.factory import build_builder, build_drive_source, drive_configured

    if not settings.blog_autopublish_enabled:
        return
    if not drive_configured(settings) or not settings.blog_autopublish_author_id:
        logger.warning("Publicador del blog activado sin Drive o sin autor configurado")
        return
    source = build_drive_source(settings)
    async with job_session(settings) as session:
        service = AutopublishService(session, source, build_builder(settings, source), settings.blog_autopublish_author_id)
        try:
            summary = await run_cycle(service, source, datetime.now(timezone.utc))
            await session.commit()
            logger.info("Publicador del blog: %s", summary)
        except Exception:
            await session.rollback()
            logger.exception("Fallo del publicador automático del blog")


def run_blog_autopublisher(settings: Settings) -> None:
    asyncio.run(_run(settings))
