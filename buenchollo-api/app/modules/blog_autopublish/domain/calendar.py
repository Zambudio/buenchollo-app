"""Calendario de publicación (decisión del dueño, lógica pura).

- Con `DAILY_THRESHOLD` (7) o más artículos pendientes: uno al día.
- Con menos: se reparten en lo que queda de semana (hasta el domingo)
  priorizando el fin de semana; p. ej. con 3 y sin nuevos, viernes, sábado y
  domingo.

Se recalcula cada día con los pendientes de ese momento, así que un artículo
nuevo cambia el plan de los días siguientes sin tocar lo ya publicado.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

DAILY_THRESHOLD = 7
PUBLISH_TIME = time(21, 0)
TIMEZONE = ZoneInfo("Europe/Madrid")

# Orden de preferencia de los días de la semana (0 = lunes): sábado, domingo,
# viernes y, entre semana, días alternos antes que seguidos.
WEEKDAY_PREFERENCE = (5, 6, 4, 2, 3, 1, 0)


def publication_days(today: date, pending: int) -> list[date]:
    """Días de esta semana (de hoy al domingo) en los que toca publicar."""
    remaining = [today + timedelta(days=d) for d in range(7 - today.weekday())]
    if pending <= 0:
        return []
    if pending >= DAILY_THRESHOLD:
        return remaining
    by_preference = sorted(remaining, key=lambda d: WEEKDAY_PREFERENCE.index(d.weekday()))
    return sorted(by_preference[:pending])


def publishes_today(today: date, pending: int) -> bool:
    return today in publication_days(today, pending)


def publish_at(day: date) -> datetime:
    """Las 21:00 de Madrid de ese día (con su horario de verano/invierno)."""
    return datetime.combine(day, PUBLISH_TIME, tzinfo=TIMEZONE)
