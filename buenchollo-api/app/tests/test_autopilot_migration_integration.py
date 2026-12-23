"""Migración `20261222120000` contra PostgreSQL real: se revierte y se vuelve a
aplicar con datos, dentro de una transacción que al final se deshace.

El esquema de CI lo crea el ORM, así que tras `downgrade` + `upgrade` debe
quedar igual que el que declaran los modelos."""

import importlib.util
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit

import pytest
import pytest_asyncio
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import insert, inspect, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.base import Base
from app.core.config import get_settings
from app.modules.deals.domain.models import Deal

pytestmark = [
    pytest.mark.integration,
    pytest.mark.asyncio,
    # Crean y borran tablas: solo en una BD desechable, nunca en Supabase.
    pytest.mark.skipif("supabase" in (urlsplit(get_settings().database_url or "").hostname or ""),
                       reason="solo contra una BD desechable"),
]

_FILE = Path(__file__).resolve().parents[2] / "alembic" / "versions" / "20261222120000_deal_autopilot.py"
_NEW_TABLES = {"autopilot_state", "autopilot_candidates", "autopilot_products"}
_TOUCHED = _NEW_TABLES | {"scheduled_deals", "facebook_posts", "instagram_posts", "whatsapp_posts"}


def _migration():
    spec = importlib.util.spec_from_file_location("deal_autopilot_migration", _FILE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _apply(sync_conn, step: str) -> None:
    with Operations.context(MigrationContext.configure(sync_conn)):
        getattr(_migration(), step)()


def _columns(sync_conn) -> dict[str, dict[str, bool]]:
    inspector = inspect(sync_conn)
    existing = set(inspector.get_table_names())
    return {
        table: {c["name"]: c["nullable"] for c in inspector.get_columns(table)}
        for table in _TOUCHED if table in existing
    }


@pytest_asyncio.fixture
async def conn():
    engine = create_async_engine(get_settings().database_url, connect_args={"statement_cache_size": 0})
    connection = await engine.connect()
    trans = await connection.begin()
    try:
        yield connection
    finally:
        await trans.rollback()
        await connection.close()
        await engine.dispose()


async def _manual_schedule(conn) -> str:
    deal_id, schedule_id = str(uuid.uuid4()), str(uuid.uuid4())
    await conn.execute(insert(Deal.__table__).values(
        id=deal_id, title="x", slug=f"mig-{deal_id}", current_price=10, images=[],
        affiliate_url="https://www.amazon.es/dp/B000000000", status="scheduled",
    ))
    await conn.execute(text(
        "INSERT INTO scheduled_deals (id, deal_id, web_ready, title, description_web, telegram_text, offer_price, "
        "discount_percentage, affiliate_url, store_name, scheduled_at, status) "
        "VALUES (:id, :deal, true, 'x', '', 'x', 10, 0, 'u', 'Amazon', now(), 'programado')"
    ), {"id": schedule_id, "deal": deal_id})
    return schedule_id


async def test_se_revierte_y_se_vuelve_a_aplicar_conservando_lo_programado(conn):
    await conn.run_sync(_apply, "downgrade")
    before = await conn.run_sync(_columns)
    assert not _NEW_TABLES & before.keys()
    assert "origin" not in before["scheduled_deals"] and "sending_at" not in before["facebook_posts"]
    schedule_id = await _manual_schedule(conn)

    await conn.run_sync(_apply, "upgrade")

    row = (await conn.execute(
        text("SELECT origin, claimed_at, auto_data, status::text FROM scheduled_deals WHERE id = :id"),
        {"id": schedule_id},
    )).one()
    assert tuple(row) == ("manual", None, None, "programado")
    declared = {t: {c.name: c.nullable for c in Base.metadata.tables[t].columns} for t in _TOUCHED}
    applied = await conn.run_sync(_columns)
    assert {t: applied[t].keys() for t in _TOUCHED} == {t: declared[t].keys() for t in _TOUCHED}
    for table in _NEW_TABLES:
        assert applied[table] == declared[table], table

    # Y se puede volver atrás con la programación dentro.
    await conn.run_sync(_apply, "downgrade")
    assert (await conn.execute(
        text("SELECT count(*) FROM scheduled_deals WHERE id = :id"), {"id": schedule_id}
    )).scalar_one() == 1


async def test_recien_migrada_queda_apagada(conn):
    await conn.run_sync(_apply, "downgrade")
    await conn.run_sync(_apply, "upgrade")
    assert (await conn.execute(text("SELECT id, mode, brands FROM autopilot_state"))).all() == [
        (1, "off", None)
    ]


async def test_el_codigo_anterior_puede_seguir_programando_con_el_esquema_nuevo(conn):
    """Vuelta atrás del código sin tocar la BD: su INSERT no conoce `origin`."""
    await _manual_schedule(conn)


async def test_las_tablas_nuevas_tienen_rls_sin_politicas(conn):
    await conn.run_sync(_apply, "downgrade")
    await conn.run_sync(_apply, "upgrade")
    rows = (await conn.execute(text(
        "SELECT relname, relrowsecurity FROM pg_class WHERE relname = ANY(:names) AND relkind = 'r'"
    ), {"names": sorted(_NEW_TABLES)})).all()
    assert {name for name, rls in rows if rls} == _NEW_TABLES


async def test_si_la_tabla_esta_ocupada_falla_pronto_y_limpia(conn):
    """Esperar sin límite dejaría en cola todas las lecturas de esa tabla."""
    engine = create_async_engine(get_settings().database_url, connect_args={"statement_cache_size": 0})
    try:
        async with engine.connect() as other:
            await other.execute(text("SELECT 1 FROM scheduled_deals LIMIT 1"))  # transacción abierta
            savepoint = await conn.begin_nested()
            started = time.monotonic()
            with pytest.raises(DBAPIError) as failure:
                await conn.run_sync(_apply, "downgrade")
            assert failure.value.orig.sqlstate == "55P03"  # lock_not_available, en cualquier idioma
            assert time.monotonic() - started < 10
            await savepoint.rollback()
        # Se repite cuando queda libre.
        await conn.run_sync(_apply, "downgrade")
        await conn.run_sync(_apply, "upgrade")
        assert (await conn.execute(text("SELECT mode FROM autopilot_state"))).scalar_one() == "off"
    finally:
        await engine.dispose()
