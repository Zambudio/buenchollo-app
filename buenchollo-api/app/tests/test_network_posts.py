"""Cupo diario de lo automático y envío único en las colas de redes."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.core.network_posts import being_sent, has_room_for_automatic

MADRID = ZoneInfo("Europe/Madrid")


@pytest.mark.parametrize("hour,today,room", [
    (8, 0, True), (8, 1, False), (10, 3, True), (10, 4, False), (16, 14, True), (16, 15, False), (23, 28, True),
    (23, 29, False),
])
def test_el_cupo_se_reparte_por_horas(hour, today, room):
    assert has_room_for_automatic(today, 30, datetime(2026, 12, 23, hour, tzinfo=MADRID), 8, 24) is room


def test_cero_es_sin_tope():
    assert has_room_for_automatic(500, 0, datetime(2026, 12, 23, 9, tzinfo=MADRID), 8, 24)


def test_en_envio_solo_un_rato():
    now = datetime(2026, 12, 23, 9, tzinfo=MADRID)
    assert not being_sent(None, now)
    assert being_sent(now - timedelta(minutes=9), now)
    assert not being_sent(now - timedelta(minutes=10), now)
