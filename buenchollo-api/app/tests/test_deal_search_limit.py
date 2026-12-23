"""Límite por IP de las búsquedas por texto. Los listados sin texto no cuentan:
los pide el servidor de la web, que puede compartir IP entre visitantes."""

from unittest.mock import AsyncMock, Mock

import pytest
from fastapi.testclient import TestClient

from app.core.rate_limit import limiter
from app.main import app
from app.modules.deals.api.router import get_deal_page_repository, get_deal_repository
from app.modules.deals.infrastructure.repository import DealRepository


@pytest.fixture
def client():
    repo = Mock(spec=DealRepository)
    repo.count_active = AsyncMock(return_value=0)
    repo.search_active = AsyncMock(return_value=[])
    repo.text_exists = AsyncMock(return_value=True)
    limiter.reset()
    for dependency in (get_deal_repository, get_deal_page_repository):
        app.dependency_overrides[dependency] = lambda: repo
    yield TestClient(app)
    for dependency in (get_deal_repository, get_deal_page_repository):
        app.dependency_overrides.pop(dependency, None)
    limiter.reset()


def test_limita_las_busquedas_de_una_ip_sumando_los_dos_endpoints(client):
    ip = {"CF-Connecting-IP": "192.0.2.1"}
    codes = [
        client.get("/v1/deals" if n % 2 else "/v1/deals/page", params={"search": "x"}, headers=ip).status_code
        for n in range(61)
    ]
    assert codes == [200] * 60 + [429]
    assert client.get("/v1/deals/page?search=x", headers={"CF-Connecting-IP": "192.0.2.2"}).status_code == 200
    assert client.get("/v1/deals/page", headers=ip).status_code == 200


@pytest.mark.parametrize("url", ["/v1/deals/page", "/v1/deals", "/v1/deals/page?search=%20"])
def test_los_listados_sin_texto_no_se_limitan(client, url):
    assert {client.get(url).status_code for _ in range(70)} == {200}
