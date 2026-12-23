"""De la petición HTTP a la fila guardada, contra PostgreSQL real."""

import asyncio
import uuid
from unittest.mock import AsyncMock

import asyncpg
import pytest

from app.core.config import get_settings
from app.modules.analytics.application import search_misses

pytestmark = pytest.mark.integration


def _sql(method: str, query: str, *args):
    async def run():
        conn = await asyncpg.connect(get_settings().database_url.replace("+asyncpg", ""), statement_cache_size=0)
        try:
            return await getattr(conn, method)(query, *args)
        finally:
            await conn.close()

    return asyncio.run(run())


def test_una_busqueda_sin_resultado_se_guarda_una_vez(integration_client):
    query = f"zzq{uuid.uuid4().hex[:12]}"
    try:
        for params in ({"page": 1}, {"page": 1, "sort": "recent"}, {"page": 2}, {"min_price": 5}):
            response = integration_client.get("/v1/deals/page", params={"search": f"  {query.upper()} ", **params})
            assert response.status_code == 200
            assert response.json()["total"] == 0
        assert _sql("fetchval", "SELECT sum(times) FROM search_misses WHERE query = $1", query) == 1
    finally:
        _sql("execute", "DELETE FROM search_misses WHERE query = $1", query)


def test_si_falla_el_registro_la_busqueda_responde_igual(integration_client, monkeypatch):
    save = AsyncMock(side_effect=RuntimeError("sin tabla"))
    monkeypatch.setattr(search_misses, "_save", save)
    response = integration_client.get("/v1/deals/page", params={"search": f"zzq{uuid.uuid4().hex[:12]}"})
    assert (response.status_code, response.json()["items"]) == (200, [])
    save.assert_awaited_once()
