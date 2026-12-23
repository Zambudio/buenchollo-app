"""Cuándo toca publicar. Todo se mide en hora de España, cambios de hora incluidos."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

MADRID = ZoneInfo("Europe/Madrid")
STEP = timedelta(minutes=5)
# El envío se registra unos segundos (o un par de minutos) después de su hora.
SEND_DELAY = timedelta(minutes=2)


@dataclass(frozen=True)
class Pace:
    """Intervalo que se usa a partir de `stock` chollos buenos de `families` categorías."""

    minutes: int
    stock: int
    families: int


@dataclass(frozen=True)
class RhythmPolicy:
    start_hour: int = 8
    end_hour: int = 24
    manual_gap: timedelta = timedelta(minutes=15)
    paces: tuple[Pace, ...] = (Pace(15, 16, 4), Pace(30, 8, 2), Pace(60, 0, 0))
    # Para acelerar hace falta un 25 % más que para mantenerse: así no oscila.
    speed_up_factor: float = 1.25

    @classmethod
    def from_settings(cls, s) -> "RhythmPolicy":
        return cls(
            start_hour=s.autopilot_start_hour,
            end_hour=s.autopilot_end_hour,
            manual_gap=timedelta(minutes=s.autopilot_manual_gap_minutes),
            paces=(Pace(15, s.autopilot_stock_for_15, 4), Pace(30, s.autopilot_stock_for_30, 2), Pace(60, 0, 0)),
        )


def next_mark(now: datetime) -> datetime:
    """La siguiente marca de 5 minutos, estrictamente posterior a `now`."""
    base = now.astimezone(timezone.utc).replace(second=0, microsecond=0)
    return base + timedelta(minutes=5 - base.minute % 5)


def in_window(moment: datetime, policy: RhythmPolicy) -> bool:
    return policy.start_hour <= moment.astimezone(MADRID).hour < policy.end_hour


def choose_interval(families: Sequence[str], current: int, policy: RhythmPolicy) -> int:
    """15, 30 o 60 minutos según los chollos buenos que hay en cola (uno por
    elemento, con su familia)."""
    stock, variety = len(families), len(set(families))
    for pace in policy.paces:
        needed = pace.stock * (policy.speed_up_factor if pace.minutes < current else 1)
        if stock >= needed and variety >= pace.families:
            return pace.minutes
    return policy.paces[-1].minutes


def is_due(slot: datetime, last_published: datetime | None, interval: int) -> bool:
    return last_published is None or slot - last_published >= timedelta(minutes=interval) - SEND_DELAY


def similar_window(slot: datetime, similar: timedelta) -> tuple[datetime, datetime]:
    """Entre qué horas otra publicación casi igual está demasiado cerca de `slot`. Se
    mide desde la hora programada, no desde la del envío, que va unos segundos después."""
    return slot - similar + SEND_DELAY, slot + similar


def clashes_with_manual(slot: datetime, manual_times: Sequence[datetime], policy: RhythmPolicy) -> bool:
    """¿Hay algo manual pendiente a menos de `manual_gap` de esa hora?"""
    return any(abs(slot - moment) < policy.manual_gap for moment in manual_times)


def goes_next(manual: datetime, slot: datetime, interval: int, policy: RhythmPolicy) -> bool:
    """¿Esa manual sale justo después de `slot`, sin que quepa otra automática en medio?"""
    following = slot + timedelta(minutes=interval)
    if not in_window(following, policy):  # ya no hay más hasta que se abra el horario
        local = following.astimezone(MADRID)
        opening = local.replace(hour=policy.start_hour, minute=0, second=0, microsecond=0)
        following = opening if local < opening else opening + timedelta(days=1)
    return manual < following + policy.manual_gap


def day_start(now: datetime) -> datetime:
    """Las 00:00 de hoy en España."""
    return now.astimezone(MADRID).replace(hour=0, minute=0, second=0, microsecond=0)
