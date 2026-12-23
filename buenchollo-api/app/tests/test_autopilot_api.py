"""API de administración del publicador automático: permisos y validación."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.database import get_db
from app.core.security import require_admin
from app.main import app
from app.modules.deal_autopilot.api import router as module
from app.modules.deal_autopilot.application.admin_service import AutopilotNotReadyError, missing_requirements

PATHS = [("get", "/v1/autopilot/admin/status", None), ("put", "/v1/autopilot/admin/mode", {"mode": "live"}),
         ("put", "/v1/autopilot/admin/brands", {"brands": ["Sony"]})]


@pytest.fixture
def client():
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def service(monkeypatch):
    service = SimpleNamespace(set_mode=AsyncMock(), set_brands=AsyncMock(), status=AsyncMock(return_value={
        "mode": "off", "mode_changed_at": None, "missing": [], "interval_minutes": 60, "start_hour": 8, "end_hour": 24,
        "min_discount": 20, "min_discount_expensive": 15, "expensive_from": 300, "max_discount": 50, "min_price": 12, "similar_hours": 24,
        "queue_size": 0, "queue": [], "published_today": 0, "last_published_at": None, "amazon_calls": 0,
        "amazon_limit": 600, "amazon_paused_until": None, "test_sent": 0, "test_limit": 10, "last_discovery_at": None,
        "heartbeat_at": None, "failing_since": None, "last_failure": None, "last_failure_at": None, "filter_days": 7,
        "filters": {"seen": 0, "passed": 0, "filters": []}, "brands": ["Sony*"], "custom_brands": False,
    }))
    app.dependency_overrides[module.get_service] = lambda: service
    app.dependency_overrides[get_db] = lambda: None
    app.dependency_overrides[require_admin] = lambda: SimpleNamespace(id="admin-1")
    monkeypatch.setattr(module, "audit_log", AsyncMock())
    return service


@pytest.mark.parametrize("method,path,body", PATHS)
def test_sin_sesion_no_se_entra(client, method, path, body):
    app.dependency_overrides[get_db] = lambda: None
    response = client.request(method, path, json=body)
    assert response.status_code in (401, 403)


def test_cambiar_de_modo_queda_registrado(client, service):
    assert client.put("/v1/autopilot/admin/mode", json={"mode": "test"}).status_code == 200
    assert service.set_mode.await_args.args[:2] == ("test", "admin-1")
    assert module.audit_log.await_args.kwargs["payload"] == {"mode": "test"}


@pytest.mark.parametrize("body", [{"mode": "encendido"}, {}, {"mode": None}])
def test_modo_desconocido(client, service, body):
    assert client.put("/v1/autopilot/admin/mode", json=body).status_code == 422
    service.set_mode.assert_not_awaited()


def test_falta_configuracion(client, service):
    service.set_mode.side_effect = AutopilotNotReadyError("No se puede encender: falta la clave de OpenAI")
    response = client.put("/v1/autopilot/admin/mode", json={"mode": "live"})
    assert response.status_code == 409 and "OpenAI" in response.json()["detail"]


def test_marcas_y_vuelta_a_la_lista_de_fabrica(client, service):
    assert client.put("/v1/autopilot/admin/brands", json={"brands": None}).status_code == 200
    service.set_brands.assert_awaited_with(None)
    assert client.put("/v1/autopilot/admin/brands", json={}).status_code == 422
    assert client.put("/v1/autopilot/admin/brands", json={"brands": ["x" * 81]}).status_code == 422


def test_requisitos():
    ready = Settings(
        telegram_enabled=True, telegram_bot_token="t", telegram_main_channel_id="-1", telegram_admin_channel_id="-2",
        amazon_client_id="a", amazon_client_secret="b", amazon_affiliate_tag="x-21", openai_api_key="k",
        blog_autopublish_author_id="u", deal_card_enabled=True,
    )
    assert missing_requirements(ready) == []
    same = ready.model_copy(update={"telegram_admin_channel_id": "-1"})
    assert missing_requirements(same) == ["un canal Admin distinto del principal"]
