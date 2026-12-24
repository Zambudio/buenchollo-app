"""Lo que vuelve a estar en oferta se propone para la cola automática (ADR-033): ya no
se escribe en Telegram. Las reglas de la cola se prueban en
`test_autopilot_returns_integration.py`."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.modules.catalog.application.reactivation_notifier import (
    OfferEvent,
    ReactivationNotifier,
    notifiable_events,
    should_notify,
)

NOW = datetime(2026, 11, 6, 4, 0, tzinfo=timezone.utc)
EVENT = OfferEvent("deal-1", "reactivated")


def _deal(**overrides):
    return SimpleNamespace(**{
        "id": "deal-1", "slug": "monitor", "status": "active", "source": "manual", "current_price": Decimal("289.9"),
        "admin_notified_at": None, "admin_notified_price": None, **overrides,
    })


def _notifier(deal, *, enters=True):
    return ReactivationNotifier(
        AsyncMock(), AsyncMock(get_by_id=AsyncMock(return_value=deal)), AsyncMock(propose=AsyncMock(return_value=enters))
    )


@pytest.mark.parametrize("days, price, expected", [
    (None, "10", True), (6, "10", False), (6, "9.99", True), (7, "12", True),
])
def test_una_vez_cada_7_dias_salvo_que_baje_mas(days, price, expected):
    at, last = (None, None) if days is None else (NOW - timedelta(days=days), Decimal("10"))
    assert should_notify(at, last, Decimal(price), NOW) is expected


def test_que_cambios_cuentan():
    run = SimpleNamespace(items=[
        SimpleNamespace(transition=kind, deal_id_snapshot=kind)
        for kind in ("reactivated", "offer_ended", "price_dropped", "draft_activated", "draft_no_offer", "purged")
    ])
    assert [e.deal_id for e in notifiable_events(run)] == ["reactivated", "price_dropped", "draft_activated"]


@pytest.mark.asyncio
@pytest.mark.parametrize("enters", [True, False])
async def test_se_apunta_solo_si_ha_entrado_en_la_cola(enters):
    deal = _deal()
    notifier = _notifier(deal, enters=enters)
    assert await notifier.notify([EVENT], NOW) == int(enters)
    notifier.matcher.notify_matching_alerts.assert_awaited_once_with(deal)  # las alertas de usuarios siguen igual
    notifier.queue.propose.assert_awaited_once_with(deal, NOW)
    assert (deal.admin_notified_at, deal.admin_notified_price) == (
        (NOW, Decimal("289.9")) if enters else (None, None)
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("deal, alerts", [
    (None, 0), (_deal(status="expired"), 0),
    (_deal(admin_notified_at=NOW - timedelta(days=2), admin_notified_price=Decimal("280")), 0),
    (_deal(source="auto"), 1),  # vuelve por la búsqueda, con su mínimo
])
async def test_los_que_no_se_proponen(deal, alerts):
    notifier = _notifier(deal)
    assert await notifier.notify([EVENT], NOW) == 0
    assert notifier.matcher.notify_matching_alerts.await_count == alerts
    notifier.queue.propose.assert_not_awaited()


@pytest.mark.asyncio
async def test_sin_cambios_tambien_se_renuevan_los_que_esperan():
    notifier = _notifier(None)
    assert await notifier.notify([], NOW) == 0
    notifier.queue.keep_alive.assert_awaited_once_with(NOW)
