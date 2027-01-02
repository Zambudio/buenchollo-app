"""Job de publicación programada de artículos, ejecutado desde el
contenedor dedicado `buenchollo-scheduler` (no dentro de los workers de
FastAPI — mismo motivo que `scheduled_deals`: evitar publicar N veces si
uvicorn corre con --workers N).

Sigue el mismo patrón que
`app/modules/scheduled_deals/application/publication_worker.py`: un
wrapper síncrono (`run_due_scheduled_posts`) que abre su propio engine/
sesión y ejecuta el trabajo async con `asyncio.run`, para poder
registrarse como job de `BackgroundScheduler` (síncrono).
"""
import asyncio
import logging
from collections.abc import Sequence
from datetime import datetime, timezone
from typing import Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.jobs import job_session
from app.modules.blog.domain.models import BlogPost
from app.modules.blog.infrastructure.repository import BlogPostRepository

logger = logging.getLogger(__name__)


class PublishGuard(Protocol):
    """Otro módulo puede retener artículos suyos. Lo conecta `app/scheduler.py`; el blog no
    sabe quién es."""

    async def holds(self, session: AsyncSession, post: BlogPost) -> bool:
        """Con la fila bloqueada: no puede confirmar la transacción."""
        ...

    async def warn(self, session: AsyncSession, held: Sequence[BlogPost]) -> None:
        """Después de confirmar lo publicado."""
        ...


async def _publish_due_posts(repo: BlogPostRepository, guard: PublishGuard | None = None) -> int:
    """Publica los artículos programados vencidos. Cada uno se persiste en su
    propio SAVEPOINT (cuando la sesión lo soporta) para que un fallo puntual
    no envenene la sesión ni impida procesar el resto (§10: continuar si uno
    falla, sin publicar dos veces)."""
    due = await repo.get_due_scheduled()
    published = 0
    now = datetime.now(timezone.utc)
    session = getattr(repo, "session", None)
    held = []
    for post in due:
        post_id = post.id  # si falla, el rollback caduca el objeto y ya no se puede leer
        try:
            if session is not None:
                async with session.begin_nested():
                    # Desde la lectura puede haber cambiado (portada, fecha, estado): se
                    # decide y se publica con la fila bloqueada.
                    post = await repo.lock_due(post_id)
                    if post is None:
                        continue
                    if guard and await guard.holds(session, post):
                        held.append(post)
                        continue
                    post.mark_published(now)
                    await repo.update(post)
            else:
                post.mark_published(now)
                await repo.update(post)
            published += 1
        except Exception:
            logger.exception("Error publicando artículo programado id=%s", post_id)
    if held:
        await session.commit()
        await guard.warn(session, held)
    return published


async def _run(settings: Settings, guard: PublishGuard | None) -> int:
    if not settings.database_url:
        logger.error("DATABASE_URL no configurada para el worker de publicación de blog")
        return 0
    async with job_session(settings) as session:
        try:
            repo = BlogPostRepository(session)
            count = await _publish_due_posts(repo, guard)
            await session.commit()
            if count:
                logger.info("Worker de blog publicó %d artículo(s) programado(s)", count)
            return count
        except Exception:
            await session.rollback()
            logger.exception("Fallo global del worker de publicación programada de blog")
            return 0


def run_due_scheduled_posts(settings: Settings, guard: PublishGuard | None = None) -> int:
    return asyncio.run(_run(settings, guard))
