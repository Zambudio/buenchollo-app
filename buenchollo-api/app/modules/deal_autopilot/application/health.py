"""Salud del publicador: un único aviso cuando lleva rato sin poder trabajar."""

import logging
from datetime import datetime, timedelta

from app.core import events
from app.modules.deal_autopilot.domain.models import AutopilotState
from app.modules.deal_autopilot.domain.rhythm import MADRID, RhythmPolicy, day_start, in_window

logger = logging.getLogger(__name__)

FAILING_FOR = timedelta(minutes=90)
NO_SEARCHES_FOR = timedelta(hours=3)
SILENT_FOR = timedelta(minutes=30)


async def record_failure(repo, detail: str, now: datetime, *, sending: bool = False) -> None:
    """`sending`: falla el envío, no la preparación."""
    logger.warning("Publicador automático: %s", detail)
    await repo.mark_failing(detail[:300], now, sending=sending, same_failure=FAILING_FOR)


def problem(state: AutopilotState, now: datetime, rhythm: RhythmPolicy) -> str | None:
    """Qué lo tiene parado, si lleva ya bastante. Una cola vacía no es un problema."""
    opened = day_start(now) + timedelta(hours=rhythm.start_hour)
    if state.failing_since is not None and now - state.last_failure_at < FAILING_FOR:
        # Sigue fallando. Las horas de cierre no cuentan.
        if now - max(state.failing_since, opened) >= FAILING_FOR:
            return state.last_failure or "fallo repetido"
    since = max(m for m in (state.last_discovery_at, state.mode_changed_at, opened) if m is not None)
    if now - since >= NO_SEARCHES_FOR:
        recent = state.last_failure_at is not None and state.last_failure_at >= since
        return state.last_failure if recent and state.last_failure else "no se está pudiendo buscar en Amazon"
    return None


async def check_health(repo, state: AutopilotState, now: datetime, rhythm: RhythmPolicy) -> bool:
    """Avisa una vez por incidencia. True si ha avisado."""
    if not in_window(now, rhythm):
        return False
    reason = problem(state, now, rhythm)
    if reason is None:
        if state.incident_alerted_at is not None:
            await repo.update_state(incident_alerted_at=None)
            await repo.commit()
        return False
    if not await repo.claim_incident(now):
        return False
    await repo.commit()
    await events.publish(events.AdminAlert(
        f"🛑 La publicación automática de chollos está parada: {reason}. Lo sigue intentando sola. "
        "Las publicaciones a mano no se ven afectadas."
    ))
    return True


async def check_heartbeat(repo, now: datetime) -> bool:
    """Lo comprueba la API, no el scheduler, que es lo que vigila."""
    if not await repo.claim_incident(now, stale_before=now - SILENT_FOR):
        return False
    await repo.commit()
    await events.publish(events.AdminAlert(
        "🛑 La publicación automática no da señales desde hace más de "
        f"{int(SILENT_FOR.total_seconds() // 60)} minutos ({now.astimezone(MADRID):%H:%M}). "
        "El scheduler (contenedor buenchollo-scheduler) puede estar parado; lo programado a mano tampoco saldría."
    ))
    return True
