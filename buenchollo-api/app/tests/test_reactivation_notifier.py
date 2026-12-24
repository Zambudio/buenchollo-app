"""Lo que vuelve a estar en oferta se propone para la cola automática (ADR-033): ya no
se escribe en Telegram. Las reglas de la cola se prueban en
`test_autopilot_returns_integration.py`."""
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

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


def _notifier(deal, *, enters=True, pending=()):
    return ReactivationNotifier(
        AsyncMock(), AsyncMock(get_by_id=AsyncMock(return_value=deal), savepoint=Mock(return_value=nullcontext())),
        AsyncMock(propose=AsyncMock(return_value=enters), pending=AsyncMock(return_value=list(pending))),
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
    (_deal(source="auto"), 1),  # vuelve por la búsqueda, con su mínimo
])
async def test_los_que_no_se_proponen(deal, alerts):
    notifier = _notifier(deal)
    assert await notifier.notify([EVENT], NOW) == 0
    assert notifier.matcher.notify_matching_alerts.await_count == alerts
    notifier.queue.propose.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_los_7_dias_solo_les_afecta_en_las_alertas():
    """Una propuesta que no llegó a salir no puede impedir la siguiente."""
    deal = _deal(admin_notified_at=NOW - timedelta(days=2), admin_notified_price=Decimal("280"))
    notifier = _notifier(deal)
    assert await notifier.notify([EVENT], NOW) == 1
    notifier.matcher.notify_matching_alerts.assert_not_awaited()


@pytest.mark.asyncio
async def test_los_pendientes_se_proponen_una_vez_y_sin_repetir_alertas():
    deal = _deal()
    notifier = _notifier(deal, pending=["deal-1", "deal-2"])
    assert await notifier.notify([EVENT], NOW) == 2
    assert [call.args for call in notifier.deal_repo.get_by_id.await_args_list] == [("deal-1",), ("deal-2",)]
    notifier.matcher.notify_matching_alerts.assert_awaited_once()


@pytest.mark.asyncio
async def test_un_fallo_en_las_alertas_no_impide_proponerlo():
    notifier = _notifier(_deal())
    notifier.matcher.notify_matching_alerts.side_effect = RuntimeError("caída")
    assert await notifier.notify([EVENT], NOW) == 1
    notifier.queue.keep_alive.assert_awaited_once_with(NOW)


@pytest.mark.asyncio
async def test_las_alertas_van_al_final():
    """Su turno se guarda hasta el commit: pedirlo antes de tocar otras filas podría
    bloquearse con el programador."""
    notifier, order = _notifier(_deal()), []
    notifier.matcher.notify_matching_alerts.side_effect = lambda deal: order.append("alertas")
    notifier.queue.propose.side_effect = lambda deal, now: order.append("cola")
    notifier.queue.keep_alive.side_effect = lambda now: order.append("renovar")
    await notifier.notify([EVENT], NOW)
    assert order == ["cola", "renovar", "alertas"]


@pytest.mark.asyncio
async def test_sin_cambios_tambien_se_renuevan_los_que_esperan():
    notifier = _notifier(None)
    assert await notifier.notify([], NOW) == 0
    notifier.queue.keep_alive.assert_awaited_once_with(NOW)
