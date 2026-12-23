"""De la petición HTTP a la fila guardada, contra PostgreSQL real."""

import asyncio
import random
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import AsyncMock

import asyncpg
import pytest

from app.core.config import get_settings
from app.modules.analytics.application import search_misses

pytestmark = pytest.mark.integration


def _word() -> str:
    """Solo letras: con cifras al azar podría parecer un teléfono y descartarse."""
    return "zzq" + "".join(random.choices("bcdfghjklm", k=12))


def _sql(method: str, query: str, *args):
    async def run():
        conn = await asyncpg.connect(get_settings().database_url.replace("+asyncpg", ""), statement_cache_size=0)
        try:
            return await getattr(conn, method)(query, *args)
        finally:
            await conn.close()

    return asyncio.run(run())


def test_una_busqueda_sin_resultado_se_guarda_una_vez(integration_client):
    query = _word()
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
    response = integration_client.get("/v1/deals/page", params={"search": _word()})
    assert (response.status_code, response.json()["items"]) == (200, [])
    save.assert_awaited_once()


def test_mas_busquedas_fallidas_a_la_vez_que_conexiones(integration_client):
    """La petición suelta su conexión antes de registrar: si no, con el pool
    lleno (3+2) todas esperan a otra conexión y no se guarda nada."""
    prefix = _word()

    def search(n: int):
        return integration_client.get(
            "/v1/deals/page",
            params={"search": f"{prefix} {n}"},
            headers={"CF-Connecting-IP": f"192.0.2.{n}"},
        )

    try:
        with ThreadPoolExecutor(20) as pool:
            assert {r.status_code for r in pool.map(search, range(20))} == {200}
        assert _sql("fetchval", "SELECT count(*) FROM search_misses WHERE query LIKE $1", f"{prefix}%") == 20
    finally:
        _sql("execute", "DELETE FROM search_misses WHERE query LIKE $1", f"{prefix}%")
