"""Guardas del repositorio: una sola cabeza de Alembic y pruebas solo contra una base local."""

from pathlib import Path

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory

from conftest import _is_local_database

API_ROOT = Path(__file__).resolve().parents[2]


def test_alembic_tiene_una_sola_cabeza():
    config = Config()
    config.set_main_option("script_location", str(API_ROOT / "alembic"))
    assert len(ScriptDirectory.from_config(config).get_heads()) == 1


@pytest.mark.parametrize(("url", "local"), [
    ("postgresql+asyncpg://test:test@localhost:5432/test", True),
    ("postgresql+asyncpg://test:test@127.0.0.1:55432/test", True),
    ("postgresql+asyncpg://user:pass@db.example.com:6543/postgres", False),
    ("", False),
    (None, False),
])
def test_solo_una_base_local_vale_para_integracion(url, local):
    assert _is_local_database(url) is local
