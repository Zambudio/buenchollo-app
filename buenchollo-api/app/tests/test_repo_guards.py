"""Guardas del repositorio: una sola cabeza de Alembic y pruebas solo contra una base local."""

from pathlib import Path

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory

from app.core.config import Settings
from conftest import _is_local_database, pytest_collection_modifyitems

API_ROOT = Path(__file__).resolve().parents[2]


def test_alembic_tiene_una_sola_cabeza():
    config = Config()
    config.set_main_option("script_location", str(API_ROOT / "alembic"))
    assert len(ScriptDirectory.from_config(config).get_heads()) == 1


@pytest.mark.parametrize(("url", "local"), [
    ("postgresql+asyncpg://test:test@localhost:5432/test", True),
    ("postgresql+asyncpg://test:test@127.0.0.1:55432/test", True),
    ("postgresql+asyncpg://user:pass@db.example.com:6543/postgres", False),
    ("postgresql+asyncpg://test:test@localhost:5432/test?host=db.example.com", False),
    ("", False),
    (None, False),
])
def test_solo_una_base_local_vale_para_integracion(url, local):
    assert _is_local_database(url) is local


@pytest.mark.parametrize(("host", "skipped"), [("localhost", []), ("db.example.com", ["integration"])])
def test_sin_base_local_se_saltan_solo_las_de_integracion(monkeypatch, host, skipped):
    class Item:
        def __init__(self, marker):
            self.marker, self.added = marker, []

        def get_closest_marker(self, name):
            return name if name == self.marker else None

        def add_marker(self, mark):
            self.added.append(mark.name)

    settings = Settings(database_url=f"postgresql+asyncpg://test:test@{host}:5432/test")
    monkeypatch.setattr("app.core.config.get_settings", lambda: settings)
    items = [Item("integration"), Item("asyncio")]

    pytest_collection_modifyitems(items)

    assert [item.marker for item in items if item.added == ["skip"]] == skipped
