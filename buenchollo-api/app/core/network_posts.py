"""Reglas comunes de las colas de redes (Instagram, Facebook y WhatsApp).

- Envío único: `sending_at` se confirma en BD justo antes de publicar. Si el
  proceso cae a mitad, al volver no se sabe si salió: no se reenvía.
- Cupo de lo automático: tope diario repartido por horas, para que no se gaste
  por la mañana. Lo manual cuenta para el total, pero nunca se frena.
- Repetidos y caducados: el mismo chollo no se encola otra vez en 24 h (salvo que
  el dueño lo repita a propósito), y se descarta si al ir a publicarlo ya no está en
  oferta o lleva más de 24 h en la cola."""

import math
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import requests
from urllib3.exceptions import NewConnectionError

from app.core.jobs import SCHEDULER_TIMEZONE

UNCONFIRMED_AFTER = timedelta(minutes=10)
UNCONFIRMED = "Publicada sin confirmar: el servicio se reinició durante el envío"
# El mismo chollo no se repite en una red en este plazo (p. ej. si sale en el
# canal principal y en el Admin).
DEDUP_WINDOW = timedelta(hours=24)
EXPIRED = "Caducada: el chollo ya no está en oferta"
# Lo que lleva más tiempo en la cola ya no se publica.
MAX_AGE = timedelta(hours=24)
TOO_OLD = "Caducada sin publicarse"
_TZ = ZoneInfo(SCHEDULER_TIMEZONE)


def being_sent(sending_at: datetime | None, now: datetime) -> bool:
    """Otro proceso la está publicando ahora mismo."""
    return sending_at is not None and now - sending_at < UNCONFIRMED_AFTER


def never_connected(exc: requests.RequestException) -> bool:
    """Solo es seguro que no llegó si no se pudo abrir la conexión o la dirección no vale."""
    if isinstance(exc, (requests.ConnectTimeout, ValueError)):
        return True
    reason = getattr(exc.args[0], "reason", None) if exc.args else None
    return isinstance(reason, NewConnectionError)


def start_of_day(now: datetime) -> datetime:
    return now.astimezone(_TZ).replace(hour=0, minute=0, second=0, microsecond=0)


def has_room_for_automatic(today: int, daily_total: int, now: datetime, start_hour: int, end_hour: int) -> bool:
    """¿Cabe otra publicación automática, llevando `today` en el día? 0 = sin tope."""
    if daily_total <= 0:
        return True
    local = now.astimezone(_TZ)
    elapsed = (local.hour + local.minute / 60 - start_hour) / max(1, end_hour - start_hour)
    allowed = max(1, math.ceil(daily_total * min(1.0, max(0.0, elapsed))))
    return today < min(daily_total, allowed)
