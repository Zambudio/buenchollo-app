"""Tests unitarios para AlertMatcher.

Los repositorios se mockean. Verifican que sólo se crean notificaciones cuando
el deal está activo y se evita notificar alertas ya disparadas previamente.
"""
from contextlib import nullcontext
from unittest.mock import AsyncMock, MagicMock
import pytest

from app.modules.alerts.application.alert_matcher import AlertMatcher
from app.modules.deals.domain.models import Deal


def _make_deal(status: str = "active") -> Deal:
    return Deal(
        id="deal-1",
        title="Producto X",
        slug="producto-x",
        current_price=10.0,
        affiliate_url="https://example.com",
        status=status,
    )


def _make_alert(alert_id: str, user_id: str = "user-1", name: str = "Mi alerta"):
    """Stub mínimo con los atributos que usa el matcher."""
    alert = MagicMock()
    alert.id = alert_id
    alert.user_id = user_id
    alert.name = name
    return alert


def _build_matcher(matching_alerts: list, already_notified: set[str] | None = None):
    already_notified = already_notified or set()
    alerts_repo = MagicMock()
    alerts_repo.get_matching_for_deal = AsyncMock(return_value=matching_alerts)
    alerts_repo.mark_triggered = AsyncMock()
    alerts_repo.lock_notices = AsyncMock()
    alerts_repo.savepoint = MagicMock(return_value=nullcontext())

    notifications_repo = MagicMock()
    notifications_repo.notified_user_ids = AsyncMock(return_value=already_notified)
    notifications_repo.create_many = AsyncMock()
    notifications_repo.alert_counts = AsyncMock(return_value={})
    notifications_repo.alert_groups = AsyncMock(return_value={})

    matcher = AlertMatcher(alerts_repo, notifications_repo)
    return matcher, alerts_repo, notifications_repo


@pytest.mark.asyncio
async def test_no_notifica_si_el_deal_no_esta_activo():
    matcher, alerts_repo, notifications_repo = _build_matcher([_make_alert("a1")])

    created = await matcher.notify_matching_alerts(_make_deal(status="draft"))

    assert created == 0
    alerts_repo.get_matching_for_deal.assert_not_called()
    notifications_repo.create_many.assert_not_called()


@pytest.mark.asyncio
async def test_crea_una_notificacion_por_persona():
    matcher, alerts_repo, notifications_repo = _build_matcher(
        [_make_alert("a1"), _make_alert("a2"), _make_alert("a3", "user-2")]
    )

    created = await matcher.notify_matching_alerts(_make_deal())

    assert created == 2
    # Una sola consulta y una sola escritura, coincidan las alertas que coincidan.
    notifications_repo.notified_user_ids.assert_awaited_once_with("deal-1")
    notifications_repo.create_many.assert_awaited_once()
    rows = notifications_repo.create_many.await_args.args[0]
    assert [(row["user_id"], row["alert_id"]) for row in rows] == [("user-1", "a1"), ("user-2", "a3")]
    [marked] = alerts_repo.mark_triggered.await_args.args
    assert [a.id for a in marked] == ["a1", "a2", "a3"]


@pytest.mark.asyncio
async def test_omite_a_quien_ya_se_aviso_del_mismo_deal():
    matcher, _, notifications_repo = _build_matcher(
        [_make_alert("a1"), _make_alert("a2", "user-2")],
        already_notified={"user-1"},
    )

    created = await matcher.notify_matching_alerts(_make_deal())

    assert created == 1
    [payload] = notifications_repo.create_many.await_args.args[0]
    assert payload["alert_id"] == "a2"
    assert payload["deal_id"] == "deal-1"
    assert payload["link_url"] == "/chollo/producto-x"


@pytest.mark.asyncio
async def test_devuelve_cero_si_no_hay_coincidencias():
    matcher, _, notifications_repo = _build_matcher([])

    created = await matcher.notify_matching_alerts(_make_deal())

    assert created == 0
    notifications_repo.create_many.assert_not_called()


@pytest.mark.asyncio
async def test_un_fallo_al_avisar_no_llega_a_quien_publica():
    matcher, _, notifications_repo = _build_matcher([_make_alert("a1")])
    notifications_repo.create_many.side_effect = RuntimeError("caída")

    assert await matcher.notify_matching_alerts(_make_deal()) == 0
