from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.core.discount import DiscountTooLow
from app.modules.scheduled_deals.application.schedule_service import ScheduleService
from app.modules.scheduled_deals.domain.exceptions import InvalidSchedule
from app.modules.scheduled_deals.domain.models import ScheduledDealStatus
from app.modules.scheduled_deals.infrastructure.repository import ScheduledDealRepository


@pytest.mark.asyncio
async def test_telegram_schedule_keeps_web_as_draft_when_category_is_missing():
    scheduled_at = (datetime.now(timezone.utc) + timedelta(days=1)).replace(
        minute=0, second=0, microsecond=0
    )
    deal = SimpleNamespace(id="deal-id")
    deal_service = SimpleNamespace(create_deal=AsyncMock(return_value=deal))
    repo = SimpleNamespace(create=AsyncMock(side_effect=lambda value: value))
    service = ScheduleService(repo, deal_service)
    result = await service.create(
        {
            "asin": "B0D9WH9WLD", "title": "TV", "category_id": None,
            "offer_price": 20, "affiliate_url": "https://amazon.es/dp/B0D9WH9WLD",
            "telegram_text": "TV por 20 €", "scheduled_at": scheduled_at,
        },
        "user-id",
    )
    assert result.web_ready is False
    assert result.category_id is None
    created_web = deal_service.create_deal.await_args.args[0]
    assert created_web["status"] == "draft"
    assert created_web["scheduled_for"] is None


@pytest.mark.asyncio
async def test_completed_web_fields_activate_linked_schedule():
    scheduled_at = (datetime.now(timezone.utc) + timedelta(days=1)).replace(
        minute=0, second=0, microsecond=0
    )
    scheduled = SimpleNamespace(
        id="schedule-id", deal_id="deal-id", status=ScheduledDealStatus.SCHEDULED,
        scheduled_at=scheduled_at, deal=SimpleNamespace(expires_at=None),
        asin="B0D9WH9WLD", category_id=None, affiliate_url="https://amazon.es",
        offer_price=20, regular_price=None, web_ready=False,
    )
    repo = SimpleNamespace(get_by_id=AsyncMock(return_value=scheduled), update=AsyncMock(side_effect=lambda value: value))
    deal_service = SimpleNamespace(update_deal=AsyncMock())
    await ScheduleService(repo, deal_service).update("schedule-id", {"category_id": "cat-id"})
    assert scheduled.web_ready is True
    assert deal_service.update_deal.await_args.args[1]["status"] == "scheduled"


@pytest.mark.asyncio
async def test_reschedule_updates_queue_and_linked_web_deal():
    now = datetime.now(timezone.utc)
    minutes_to_boundary = 5 - (now.minute % 5)
    original = (now + timedelta(minutes=minutes_to_boundary)).replace(second=0, microsecond=0)
    target = original + timedelta(days=1)
    scheduled = SimpleNamespace(
        id="schedule-id",
        deal_id="deal-id",
        status=ScheduledDealStatus.SCHEDULED,
        scheduled_at=original, offer_price=70, regular_price=100,
        deal=SimpleNamespace(expires_at=target + timedelta(days=1)),
    )
    repo = SimpleNamespace(
        get_by_id=AsyncMock(return_value=scheduled),
        update=AsyncMock(side_effect=lambda value: value),
    )
    deal_service = SimpleNamespace(update_deal=AsyncMock())
    service = ScheduleService(repo, deal_service)

    result = await service.reschedule("schedule-id", target)

    assert result.scheduled_at == target
    repo.update.assert_awaited_once_with(scheduled)
    deal_service.update_deal.assert_awaited_once_with(
        "deal-id", {"scheduled_for": target}
    )


@pytest.mark.asyncio
async def test_editar_por_debajo_del_descuento_minimo_no_guarda_nada():
    at = datetime.now(timezone.utc) + timedelta(hours=1)
    scheduled = SimpleNamespace(
        id="schedule-id", deal_id="deal-id", status=ScheduledDealStatus.SCHEDULED, scheduled_at=at,
        offer_price=70, regular_price=100, deal=SimpleNamespace(expires_at=None),
    )
    repo = SimpleNamespace(get_by_id=AsyncMock(return_value=scheduled), update=AsyncMock())
    deal_service = SimpleNamespace(update_deal=AsyncMock())

    with pytest.raises(DiscountTooLow, match="es del 5 %"):
        await ScheduleService(repo, deal_service).update("schedule-id", {"offer_price": 95})

    assert scheduled.offer_price == 70
    repo.update.assert_not_awaited()
    deal_service.update_deal.assert_not_awaited()


@pytest.mark.asyncio
async def test_reschedule_rejects_date_after_deal_expiry():
    now = datetime.now(timezone.utc)
    target = (now + timedelta(days=2)).replace(minute=0, second=0, microsecond=0)
    scheduled = SimpleNamespace(
        id="schedule-id",
        deal_id="deal-id",
        status=ScheduledDealStatus.SCHEDULED,
        scheduled_at=now + timedelta(hours=1),
        deal=SimpleNamespace(expires_at=now + timedelta(days=1)),
    )
    repo = SimpleNamespace(get_by_id=AsyncMock(return_value=scheduled), update=AsyncMock())
    deal_service = SimpleNamespace(update_deal=AsyncMock())
    service = ScheduleService(repo, deal_service)

    with pytest.raises(InvalidSchedule, match="anterior a la caducidad"):
        await service.reschedule("schedule-id", target)

    repo.update.assert_not_awaited()
    deal_service.update_deal.assert_not_awaited()


@pytest.mark.asyncio
async def test_repository_update_refreshes_server_generated_updated_at():
    session = SimpleNamespace(flush=AsyncMock(), refresh=AsyncMock())
    scheduled = SimpleNamespace()
    repo = ScheduledDealRepository(session)

    result = await repo.update(scheduled)

    assert result is scheduled
    session.flush.assert_awaited_once()
    session.refresh.assert_awaited_once_with(scheduled, attribute_names=["updated_at"])


def test_next_slot_advances_two_hours_after_latest_schedule():
    now = datetime(2026, 7, 21, 10, 0, tzinfo=timezone.utc)
    latest = datetime(2026, 7, 24, 16, 0, tzinfo=timezone.utc)  # 18:00 Madrid

    result = ScheduleService.calculate_next_slot(latest, now)

    assert result == datetime(2026, 7, 24, 18, 0, tzinfo=timezone.utc)  # 20:00 Madrid


def test_next_slot_rolls_from_22_to_next_day_at_08():
    now = datetime(2026, 7, 21, 10, 0, tzinfo=timezone.utc)
    latest = datetime(2026, 7, 24, 20, 0, tzinfo=timezone.utc)  # 22:00 Madrid

    result = ScheduleService.calculate_next_slot(latest, now)

    assert result == datetime(2026, 7, 25, 6, 0, tzinfo=timezone.utc)  # 08:00 Madrid


@pytest.mark.asyncio
async def test_get_scheduled_deal_by_linked_web_deal_id():
    scheduled = SimpleNamespace(id="schedule-id")
    repo = SimpleNamespace(get_by_deal_id=AsyncMock(return_value=scheduled))
    service = ScheduleService(repo, SimpleNamespace())

    result = await service.get_by_deal_id("deal-id")

    assert result is scheduled
    repo.get_by_deal_id.assert_awaited_once_with("deal-id")


# --- Reaprovechar un chollo existente (autorrelleno con ASIN duplicado) ---


def _future_slot():
    return (datetime.now(timezone.utc) + timedelta(days=1)).replace(
        minute=0, second=0, microsecond=0
    )


def _schedule_data(**overrides):
    data = {
        "asin": "B0D9WH9WLD", "title": "TV nueva", "category_id": "cat-id",
        "offer_price": 15, "regular_price": 30, "affiliate_url": "https://amazon.es/dp/B0D9WH9WLD",
        "telegram_text": "TV por 15 €", "scheduled_at": _future_slot(), "deal_id": "deal-id",
    }
    data.update(overrides)
    return data


def _reuse_service(existing_status, previous=None):
    existing = SimpleNamespace(id="deal-id", status=existing_status, external_id="B0D9WH9WLD")
    deal_service = SimpleNamespace(
        repo=SimpleNamespace(get_by_id=AsyncMock(return_value=existing)),
        create_deal=AsyncMock(return_value=existing),
    )
    repo = SimpleNamespace(
        get_by_deal_id=AsyncMock(return_value=previous),
        create=AsyncMock(side_effect=lambda value: value),
        update=AsyncMock(side_effect=lambda value: value),
    )
    return ScheduleService(repo, deal_service), repo, deal_service


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["draft", "expired"])
async def test_borrador_o_sin_oferta_se_reaprovecha_como_un_chollo_nuevo(status):
    service, repo, deal_service = _reuse_service(status)

    result = await service.create(_schedule_data(), "user-id")

    web, _user = deal_service.create_deal.await_args.args
    assert deal_service.create_deal.await_args.kwargs == {"revive_id": "deal-id"}
    assert web["status"] == "scheduled"
    assert web["current_price"] == 15
    assert result.deal_id == "deal-id"
    repo.create.assert_awaited_once()


@pytest.mark.asyncio
async def test_programar_de_nuevo_un_publicado_lo_deja_en_la_web_y_reutiliza_la_fila():
    previous = SimpleNamespace(
        status=ScheduledDealStatus.PUBLISHED, cancellation_reason="x", offer_price=30
    )
    service, repo, deal_service = _reuse_service("active", previous)

    result = await service.create(_schedule_data(), "user-id")

    web = deal_service.create_deal.await_args.args[0]
    assert web["status"] == "active"
    assert web["scheduled_for"] is None
    assert result is previous
    assert previous.status == ScheduledDealStatus.SCHEDULED
    assert previous.cancellation_reason is None
    assert previous.offer_price == 15
    repo.create.assert_not_awaited()
    repo.update.assert_awaited_once_with(previous)


@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["active", "draft", "scheduled"])
async def test_no_se_programa_dos_veces_el_mismo_chollo(status):
    from app.modules.scheduled_deals.domain.exceptions import DealAlreadyScheduled

    pending = SimpleNamespace(status=ScheduledDealStatus.SCHEDULED)
    service, repo, deal_service = _reuse_service(status, pending)

    with pytest.raises(DealAlreadyScheduled):
        await service.create(_schedule_data(), "user-id")
    deal_service.create_deal.assert_not_awaited()


@pytest.mark.asyncio
async def test_no_reaprovecha_un_chollo_de_otro_producto():
    service, _repo, deal_service = _reuse_service("draft")

    with pytest.raises(InvalidSchedule, match="otro producto"):
        await service.create(_schedule_data(asin="B000000000"), "user-id")
    deal_service.create_deal.assert_not_awaited()


@pytest.mark.asyncio
async def test_cancelar_la_reprogramacion_de_un_publicado_no_lo_quita_de_la_web():
    scheduled = SimpleNamespace(
        id="schedule-id", deal_id="deal-id", status=ScheduledDealStatus.SCHEDULED,
        deal=SimpleNamespace(status="active"),
    )
    repo = SimpleNamespace(get_by_id=AsyncMock(return_value=scheduled), delete=AsyncMock())
    deal_service = SimpleNamespace(update_deal=AsyncMock())

    await ScheduleService(repo, deal_service).delete("schedule-id")

    deal_service.update_deal.assert_not_awaited()
    repo.delete.assert_awaited_once_with(scheduled)


@pytest.mark.asyncio
async def test_editar_la_reprogramacion_de_un_publicado_no_cambia_su_estado_web():
    slot = _future_slot()
    scheduled = SimpleNamespace(
        id="schedule-id", deal_id="deal-id", status=ScheduledDealStatus.SCHEDULED,
        scheduled_at=slot, deal=SimpleNamespace(status="active", expires_at=None),
        asin="B0D9WH9WLD", category_id="cat-id", affiliate_url="https://amazon.es",
        offer_price=20, regular_price=None, web_ready=True,
    )
    repo = SimpleNamespace(get_by_id=AsyncMock(return_value=scheduled), update=AsyncMock(side_effect=lambda v: v))
    deal_service = SimpleNamespace(update_deal=AsyncMock())

    await ScheduleService(repo, deal_service).update(
        "schedule-id", {"offer_price": 18, "scheduled_at": slot + timedelta(hours=2)}
    )

    changes = deal_service.update_deal.await_args.args[1]
    assert changes == {"current_price": 18}


@pytest.mark.asyncio
async def test_reaprovechar_bloquea_la_fila_del_chollo_antes_de_mirar_su_programacion():
    """Sin el bloqueo, dos peticiones a la vez veían «sin programación
    pendiente» y creaban dos o sobrescribían la otra."""
    service, repo, deal_service = _reuse_service("draft")

    await service.create(_schedule_data(), "user-id")

    deal_service.repo.get_by_id.assert_awaited_once_with("deal-id", for_update=True)
    repo.get_by_deal_id.assert_awaited_once_with("deal-id")


@pytest.mark.asyncio
async def test_repositorio_convierte_la_fila_duplicada_en_programacion_duplicada():
    from sqlalchemy.exc import IntegrityError

    from app.modules.scheduled_deals.domain.exceptions import DealAlreadyScheduled

    orig = Exception('duplicate key value violates unique constraint "scheduled_deals_deal_id_key"')
    session = SimpleNamespace(add=lambda value: None, flush=AsyncMock(side_effect=IntegrityError("INSERT", {}, orig)))

    with pytest.raises(DealAlreadyScheduled):
        await ScheduledDealRepository(session).create(SimpleNamespace())


@pytest.mark.asyncio
async def test_repositorio_no_oculta_otras_violaciones_de_integridad():
    from sqlalchemy.exc import IntegrityError

    orig = Exception('insert or update violates foreign key constraint "scheduled_deals_category_id_fkey"')
    session = SimpleNamespace(add=lambda value: None, flush=AsyncMock(side_effect=IntegrityError("INSERT", {}, orig)))

    with pytest.raises(IntegrityError):
        await ScheduledDealRepository(session).create(SimpleNamespace())
