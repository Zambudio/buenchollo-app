"""
conftest.py — configuración global de pytest para buenchollo-api.

1. Carga el .env ANTES de que cualquier módulo de la app sea importado,
   resolviendo el problema de lru_cache en get_settings() / database.py.
2. Expone un fixture `integration_client` — un único TestClient compartido
   por todos los tests de integración para evitar cierres prematuros del
   event loop de asyncio entre clases de test.
"""
from pathlib import Path
from unittest.mock import MagicMock
import sys

# ── Mocks de dependencias externas ───────────────────────────────────────────
# Necesario antes de importar cualquier módulo de la app para evitar errores
# de compilación de wheels (supabase, amazon_paapi) en entornos de CI/dev.
_mock_supabase = MagicMock()
_mock_supabase.Client = MagicMock
_mock_supabase.create_client = MagicMock(return_value=MagicMock())
sys.modules.setdefault("supabase", _mock_supabase)
sys.modules.setdefault("amazon_paapi", MagicMock())
sys.modules.setdefault("amazon_paapi.errors", MagicMock())

# ── Variables de entorno ──────────────────────────────────────────────────────
from dotenv import load_dotenv
env_path = Path(__file__).parent / ".env"
# override=False: lo exportado en la shell (p. ej. DATABASE_URL hacia la base de
# test, docs/guides/LOCAL-ENV.md) gana al .env; con override=True un .env real
# mandaba los tests de integración a la base de producción.
load_dotenv(dotenv_path=env_path, override=False)
# Los tests nunca publican en Telegram (Settings lee el .env real por su cuenta).
import os  # noqa: E402

os.environ["TELEGRAM_ENABLED"] = "false"
# Ni esperan turno para llamar a Amazon (está simulado).
os.environ["AMAZON_PACE_ENABLED"] = "false"

# ── Registro completo del grafo de modelos SQLAlchemy ────────────────────────
# Los relationship("Category"|"Store"|...) se resuelven por nombre en la
# primera configuración del mapper. Si un test unitario importa solo Deal,
# falla porque Category/Store nunca se registraron. Forzamos la importación
# aquí para que tanto integración como unitarios arranquen con el grafo
# completo.
import app.modules.users.domain.models  # noqa: F401, E402
import app.modules.categories.domain.models  # noqa: F401, E402
import app.modules.stores.domain.models  # noqa: F401, E402
import app.modules.deals.domain.models  # noqa: F401, E402
import app.modules.submissions.domain.models  # noqa: F401, E402
import app.modules.telegram.domain.models  # noqa: F401, E402
import app.modules.alerts.domain.models  # noqa: F401, E402
import app.modules.notifications.domain.models  # noqa: F401, E402
import app.modules.comments.domain.models  # noqa: F401, E402
import app.modules.scheduled_deals.domain.models  # noqa: F401, E402
import app.modules.blog.domain.models  # noqa: F401, E402
import app.modules.blog_comments.domain.models  # noqa: F401, E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402


# ── Los tests de integración solo corren contra una base local ───────────────
# Escriben y vacían tablas: con el .env de producción cargado, un `pytest` a
# secas borraría datos reales.
def _is_local_database(url: str | None) -> bool:
    if not url:
        return False
    parsed = make_url(url)
    # `?host=` manda sobre el servidor de la URL.
    return parsed.host in {"localhost", "127.0.0.1", "::1"} and "host" not in parsed.query


def pytest_collection_modifyitems(items):
    from app.core.config import get_settings

    if _is_local_database(get_settings().database_url):
        return
    skip = pytest.mark.skip(reason="DATABASE_URL no apunta a una base de datos local")
    for item in items:
        if item.get_closest_marker("integration"):
            item.add_marker(skip)


# ── Fixture de cliente compartido ────────────────────────────────────────────


@pytest.fixture(scope="session")
def integration_client():
    """
    TestClient con lifespan activo, compartido por toda la sesión de pytest.
    Usar este fixture en tests de integración evita que cada clase de test
    abra y cierre el event loop de asyncio por separado.
    """
    from app.main import app
    with TestClient(app) as client:
        yield client
