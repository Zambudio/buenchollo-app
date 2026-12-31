"""Listado admin de chollos: buscador por texto, filtro de estado, paginación y recuento."""
from unittest.mock import AsyncMock, Mock

import pytest
from sqlalchemy.dialects import postgresql

from app.modules.deals.infrastructure.repository import DealRepository


def _sql(session) -> str:
    statement = session.execute.await_args.args[0]
    return str(
        statement.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True})
    )


def _session(rows=None):
    result = Mock()
    result.scalars.return_value.all.return_value = []
    result.all.return_value = rows or []
    session = Mock()
    session.execute = AsyncMock(return_value=result)
    return session


@pytest.mark.asyncio
async def test_listado_admin_filtra_por_texto_estado_y_pagina():
    session = _session()
    await DealRepository(session).get_all_admin(status="scheduled", q="razer", limit=50, offset=100)

    sql = _sql(session)
    assert "deals.title ILIKE '%%' || 'razer' || '%%'" in sql
    assert "deals.brand ILIKE" in sql
    assert "deals.status = 'scheduled'" in sql
    assert "LIMIT 50 OFFSET 100" in sql


@pytest.mark.asyncio
async def test_listado_admin_escapa_comodines_del_buscador():
    session = _session()
    await DealRepository(session).get_all_admin(q="50%_off")

    assert "'50/%%/_off'" in _sql(session)


@pytest.mark.asyncio
async def test_listado_admin_sin_filtros_no_restringe():
    session = _session()
    await DealRepository(session).get_all_admin(status="all", q="  ")

    sql = _sql(session)
    # La única condición es la de la subconsulta que trae la disponibilidad.
    assert "WHERE" not in sql.split("FROM deals")[-1]


@pytest.mark.asyncio
async def test_recuento_por_estado_incluye_total():
    session = _session(rows=[("active", 220), ("expired", 172), ("draft", 59), ("scheduled", 9)])
    counts = await DealRepository(session).count_admin_by_status(q="x")

    assert counts == {"all": 460, "active": 220, "expired": 172, "draft": 59, "scheduled": 9}
    assert "GROUP BY deals.status" in _sql(session)
