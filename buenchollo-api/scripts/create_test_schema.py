"""Crea el esquema de test desde los modelos ORM (CI de integración, TD-07).

El esquema real de producción es mixto: las tablas base las crearon las
migraciones SQL de Supabase (dependen de `auth.*` y RLS, irreproducibles en
un Postgres vanilla) y Alembic solo versiona cambios incrementales. Para el
CI basta con el grafo ORM completo: es exactamente la superficie que
ejercitan los repositorios en los tests de integración.

Uso (desde buenchollo-api/, con DATABASE_URL apuntando al Postgres de test):

    python scripts/create_test_schema.py
"""

import asyncio
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# Registrar el grafo completo de modelos antes de create_all (mismo orden
# que conftest.py: los relationship() se resuelven por nombre).
import app.modules.users.domain.models  # noqa: F401, E402
import app.modules.categories.domain.models  # noqa: F401, E402
import app.modules.stores.domain.models  # noqa: F401, E402
import app.modules.products.domain.models  # noqa: F401, E402
import app.modules.store_search.domain.models  # noqa: F401, E402
import app.modules.deals.domain.models  # noqa: F401, E402
import app.modules.alerts.domain.models  # noqa: F401, E402
import app.modules.notifications.domain.models  # noqa: F401, E402
import app.modules.comments.domain.models  # noqa: F401, E402
import app.modules.scheduled_deals.domain.models  # noqa: F401, E402
import app.modules.scheduled_tasks.domain.models  # noqa: F401, E402
import app.modules.blog.domain.models  # noqa: F401, E402
import app.modules.blog_comments.domain.models  # noqa: F401, E402
import app.modules.blog_autopublish.domain.models  # noqa: F401, E402
import app.modules.analytics.domain.models  # noqa: F401, E402
import app.modules.deal_autopilot.domain.models  # noqa: F401, E402
import app.modules.facebook.domain.models  # noqa: F401, E402
import app.modules.instagram.domain.models  # noqa: F401, E402
import app.modules.submissions.domain.models  # noqa: F401, E402
import app.modules.telegram.domain.models  # noqa: F401, E402
import app.modules.whatsapp.domain.models  # noqa: F401, E402
import app.core.audit.models  # noqa: F401, E402

from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import create_async_engine  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.database import Base  # noqa: E402

# Mismo seed que la migración real (alembic/versions/20260809120000_scheduled_tasks.py):
# create_all() crea las tablas pero no ejecuta migraciones, así que la fila
# única de `price_check` que los tests de integración esperan encontrar hay
# que insertarla aquí a mano. `id` se genera aquí porque el default del
# modelo ORM (ScheduledTask.id) es del lado de Python (default=), no
# server_default=, así que un INSERT en SQL crudo no lo rellena solo.
_SEED_SCHEDULED_TASKS = text(
    """
    INSERT INTO scheduled_tasks (id, task_type, enabled, frequency_preset, run_hour, config)
    VALUES (:id, 'price_check', false, 'weekly', 4, '{"price_tolerance_percent": 10}'::json)
    """
)


async def main() -> None:
    settings = get_settings()
    if not settings.database_url:
        raise SystemExit("DATABASE_URL no configurada")
    engine = create_async_engine(settings.database_url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.execute(_SEED_SCHEDULED_TASKS, {"id": str(uuid.uuid4())})
    await engine.dispose()
    print(f"Esquema creado: {len(Base.metadata.tables)} tablas")


if __name__ == "__main__":
    asyncio.run(main())
