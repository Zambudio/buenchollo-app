"""Dos pasadas del publicador del blog a la vez contra PostgreSQL real.

Cada pasada usa su propia sesión, como dos procesos del scheduler (o el job y
la CLI). Las dos leen las carpetas pendientes antes de que ninguna reserve
(barrera en `list_pending_folders`, el punto de la carrera). Con la reserva en
`blog_drive_imports`, solo una crea el post; la otra no toca nada.
Requiere DATABASE_URL; se ejecuta en el job de integración del CI.
"""

import asyncio
import threading
import uuid
from datetime import datetime, timezone

import pytest
import pytest_asyncio
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.config import get_settings
from app.modules.blog.domain.models import BlogPost
from app.modules.blog_autopublish.application.builder import BuiltArticle
from app.modules.blog_autopublish.application.job import run_cycle
from app.modules.blog_autopublish.application.service import AutopublishService
from app.modules.blog_autopublish.domain.article import Article, ArticleMeta
from app.modules.blog_autopublish.domain.calendar import TIMEZONE
from app.modules.blog_autopublish.domain.models import BlogDriveImport
from app.modules.blog_autopublish.domain.ports import FolderRef
from app.modules.users.domain.models import Profile

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

# Sábado lejano a las 10:00 de Madrid: hoy toca publicar y no hay nada programado.
NOW = datetime(2031, 3, 1, 10, 0, tzinfo=TIMEZONE).astimezone(timezone.utc)


@pytest_asyncio.fixture
async def engine():
    engine = create_async_engine(get_settings().database_url, connect_args={"statement_cache_size": 0})
    yield engine
    await engine.dispose()


@pytest_asyncio.fixture
async def ctx(engine):
    tag = uuid.uuid4().hex[:8]
    async with AsyncSession(engine, expire_on_commit=False) as session:
        user_id = str(uuid.uuid4())
        session.add(Profile(user_id=user_id, username=f"it-autopublish-{tag}"))
        await session.commit()
    yield tag, user_id
    async with AsyncSession(engine) as session:
        await session.execute(delete(BlogDriveImport).where(BlogDriveImport.drive_folder_id.like(f"it-{tag}-%")))
        await session.execute(delete(BlogPost).where(BlogPost.slug.like(f"it-{tag}-%")))
        await session.execute(delete(Profile).where(Profile.user_id == user_id))
        await session.commit()


class _Source:
    """Las dos pasadas leen los pendientes a la vez (o la espera caduca)."""

    def __init__(self, folders, barrier: threading.Barrier):
        self.folders, self.barrier = folders, barrier
        self.moved = []

    def list_pending_folders(self):
        try:
            self.barrier.wait()
        except threading.BrokenBarrierError:
            pass
        return list(self.folders)

    def move_to_published(self, folder_id):
        self.moved.append(folder_id)


class _Builder:
    def __init__(self, tag: str, fail: bool = False):
        self.tag, self.fail = tag, fail
        self.builds = 0

    def read_article(self, folder):
        return Article(title=f"Artículo {folder.id}", meta=ArticleMeta(slug=folder.id), blocks=[]), []

    def build(self, folder, categories):
        self.builds += 1
        if self.fail:
            raise RuntimeError("Amazon no responde")
        return BuiltArticle(folder, {"title": f"Artículo {folder.id}", "slug": folder.id})


async def _cycle(engine, source, builder, user_id):
    async with AsyncSession(engine, expire_on_commit=False) as session:
        service = AutopublishService(session, source, builder, user_id)
        return await run_cycle(service, source, NOW)


async def _count(engine, model, column, tag):
    async with AsyncSession(engine) as session:
        return (await session.execute(select(func.count()).select_from(model).where(column.like(f"it-{tag}-%")))).scalar()


async def test_dos_pasadas_a_la_vez_importan_la_misma_carpeta_una_sola_vez(engine, ctx):
    tag, user_id = ctx
    folder = FolderRef(f"it-{tag}-destructoras", "Destructoras", datetime(2031, 1, 1, tzinfo=timezone.utc))
    barrier = threading.Barrier(2, timeout=2)
    builders = [_Builder(tag), _Builder(tag)]

    summaries = await asyncio.gather(*(
        _cycle(engine, _Source([folder], barrier), builder, user_id) for builder in builders
    ))

    assert await _count(engine, BlogPost, BlogPost.slug, tag) == 1
    assert sum(b.builds for b in builders) == 1, summaries
    assert any("otra pasada está importando" in s for s in summaries), summaries


async def test_dos_pasadas_no_ocupan_el_mismo_dia_con_carpetas_distintas(engine, ctx):
    tag, user_id = ctx
    created = datetime(2031, 1, 1, tzinfo=timezone.utc)
    barrier = threading.Barrier(2, timeout=2)
    sources = [
        _Source([FolderRef(f"it-{tag}-a", "A", created)], barrier),
        _Source([FolderRef(f"it-{tag}-b", "B", created)], barrier),
    ]

    await asyncio.gather(*(_cycle(engine, source, _Builder(tag), user_id) for source in sources))

    assert await _count(engine, BlogPost, BlogPost.slug, tag) == 1


async def test_si_falla_se_libera_la_reserva_y_se_reintenta(engine, ctx):
    tag, user_id = ctx
    folder = FolderRef(f"it-{tag}-ssd", "SSD", datetime(2031, 1, 1, tzinfo=timezone.utc))
    barrier = threading.Barrier(1)

    with pytest.raises(RuntimeError):
        await _cycle(engine, _Source([folder], barrier), _Builder(tag, fail=True), user_id)
    assert await _count(engine, BlogDriveImport, BlogDriveImport.drive_folder_id, tag) == 0

    await _cycle(engine, _Source([folder], barrier), _Builder(tag), user_id)
    assert await _count(engine, BlogPost, BlogPost.slug, tag) == 1
    assert await _count(engine, BlogDriveImport, BlogDriveImport.drive_folder_id, tag) == 1
