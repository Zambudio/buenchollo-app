"""Migración de los avisos agrupados contra PostgreSQL real: se deshace y se vuelve a
aplicar con datos, en una transacción que al final se deshace."""

import importlib.util
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import get_settings

pytestmark = [
    pytest.mark.integration,
    pytest.mark.asyncio,
    pytest.mark.skipif("supabase" in (urlsplit(get_settings().database_url or "").hostname or ""),
                       reason="solo contra una BD desechable"),
]

_FILE = Path(__file__).resolve().parents[2] / "alembic" / "versions" / "20261224210000_grouped_alert_notices.py"


def _apply(sync_conn, step: str) -> None:
    spec = importlib.util.spec_from_file_location("grouped_notices_migration", _FILE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with Operations.context(MigrationContext.configure(sync_conn)):
        getattr(module, step)()


def _shape(sync_conn):
    inspector = inspect(sync_conn)
    return (
        {c["name"]: (str(c["type"]), c["nullable"]) for c in inspector.get_columns("notifications")},
        sorted((fk["name"], fk["options"].get("ondelete")) for fk in inspector.get_foreign_keys("notifications")),
        sorted(i["name"] for i in inspector.get_indexes("notifications")),
    )


async def test_al_volver_atras_consta_que_ya_se_aviso_y_ningun_enlace_se_rompe():
    engine = create_async_engine(get_settings().database_url, connect_args={"statement_cache_size": 0})
    async with engine.connect() as conn:
        transaction = await conn.begin()
        try:
            await conn.execute(text("DELETE FROM notifications"))
            before = await conn.run_sync(_shape)
            await conn.execute(text("""
                WITH g AS (
                    INSERT INTO notifications (id, user_id, type, title, link_url, is_read)
                    VALUES (gen_random_uuid(), gen_random_uuid(), 'alert_group', 'grupo', '/notificaciones/x', false)
                    RETURNING id, user_id
                )
                INSERT INTO notifications (id, user_id, type, title, link_url, is_read, group_id)
                SELECT gen_random_uuid(), user_id, 'alert_match', 'chollo', '/chollo/x', true, id FROM g
            """))
            await conn.run_sync(_apply, "downgrade")
            assert "group_id" not in (await conn.run_sync(_shape))[0]
            rows = await conn.execute(text("SELECT title, link_url, is_read FROM notifications ORDER BY title"))
            assert [tuple(row) for row in rows] == [
                ("chollo", "/chollo/x", True), ("grupo", "/notificaciones", False),
            ]
            await conn.run_sync(_apply, "upgrade")
            assert await conn.run_sync(_shape) == before
        finally:
            await transaction.rollback()
    await engine.dispose()
