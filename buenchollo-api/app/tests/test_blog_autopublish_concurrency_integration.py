"""Dos pasadas del publicador del blog a la vez contra PostgreSQL real.

Cada pasada usa su propia sesión, como dos procesos del scheduler (o el job y
la CLI). Las dos leen las carpetas pendientes antes de que ninguna reserve
(barrera en `list_pending_folders`, el punto de la carrera). Con la reserva en
`blog_drive_imports`, solo una crea el post; la otra no toca nada. Lo mismo al
mover a «Publicados»: solo la pasada que reserva la fila (`moving`) mueve la
carpeta.
Requiere DATABASE_URL (se salta si no hay) y hace COMMIT: se ejecuta en el job
de integración del CI, nunca contra Supabase.
"""

import asyncio
import json
import threading
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

import pytest
import pytest_asyncio
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.config import get_settings
from app.modules.blog.domain.models import BlogPost
from app.modules.blog_autopublish.application import job
from app.modules.blog_autopublish.application.builder import BuiltArticle
from app.modules.blog_autopublish.application.job import run_cycle
from app.modules.blog_autopublish.application.requeue import requeue
from app.modules.blog_autopublish.application.service import AutopublishService
from app.modules.blog_autopublish.domain.article import Article, ArticleMeta
from app.modules.blog_autopublish.domain.calendar import TIMEZONE
from app.modules.blog_autopublish.domain.models import BlogDriveImport
from app.modules.blog_autopublish.domain.ports import AIUnavailableError, FolderRef
from app.modules.users.domain.models import Profile

_DB_URL = get_settings().database_url or ""

pytestmark = [
    pytest.mark.integration,
    pytest.mark.asyncio,
    pytest.mark.skipif(not _DB_URL, reason="DATABASE_URL no configurada: test de integración con PostgreSQL"),
    pytest.mark.skipif(
        "supabase" in (urlsplit(_DB_URL).hostname or ""),
        reason="Hace COMMIT: solo contra una BD desechable (CI), nunca contra Supabase",
    ),
]

# Sábado lejano a las 10:00 de Madrid: hoy toca publicar y no hay nada programado.
NOW = datetime(2031, 3, 1, 10, 0, tzinfo=TIMEZONE).astimezone(timezone.utc)


@pytest_asyncio.fixture
async def engine():
    engine = create_async_engine(_DB_URL, connect_args={"statement_cache_size": 0})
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


class _Mover:
    """Origen que solo mueve carpetas (o falla al moverlas)."""

    def __init__(self, fail: bool = False):
        self.fail = fail
        self.moved = []

    def move_to_published(self, folder_id):
        if self.fail:
            raise RuntimeError("Drive no responde")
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


async def _published_import(engine, tag, user_id, name="mesh", status="scheduled", age=None):
    async with AsyncSession(engine, expire_on_commit=False) as session:
        post = BlogPost(title="Publicado", slug=f"it-{tag}-{name}", status="published", author_id=user_id,
                        published_at=NOW)
        session.add(post)
        await session.flush()
        record = BlogDriveImport(drive_folder_id=f"it-{tag}-{name}", folder_name=name, status=status,
                                 post_id=post.id, scheduled_for=NOW)
        session.add(record)
        await session.commit()
        if age is not None:
            await session.execute(
                update(BlogDriveImport).where(BlogDriveImport.id == record.id)
                .values(updated_at=func.now() - age)
            )
            await session.commit()
        return record.id


async def _sync(engine, source, user_id, barrier: asyncio.Barrier | None = None):
    async with AsyncSession(engine, expire_on_commit=False) as session:
        service = AutopublishService(session, source, _Builder("x"), user_id)
        if barrier is not None:
            # Las dos pasadas leen la fila antes de que ninguna la reserve.
            original = service.imports.list_by_status

            async def listed(statuses):
                rows = await original(statuses)
                await barrier.wait()
                return rows

            service.imports.list_by_status = listed
        moved = await service.sync_published()
        await session.commit()
        return moved


async def _status(engine, record_id):
    async with AsyncSession(engine) as session:
        return await session.get(BlogDriveImport, record_id)


async def test_dos_pasadas_a_la_vez_mueven_la_carpeta_una_sola_vez(engine, ctx):
    tag, user_id = ctx
    record_id = await _published_import(engine, tag, user_id)
    barrier = asyncio.Barrier(2)
    movers = [_Mover(), _Mover()]

    results = await asyncio.gather(*(_sync(engine, mover, user_id, barrier) for mover in movers))

    assert sorted(results) == [0, 1]
    assert sum(len(m.moved) for m in movers) == 1
    record = await _status(engine, record_id)
    assert record.status == "published" and record.moved_at is not None


async def test_si_falla_el_movimiento_vuelve_a_su_estado_y_se_reintenta(engine, ctx):
    tag, user_id = ctx
    record_id = await _published_import(engine, tag, user_id)

    assert await _sync(engine, _Mover(fail=True), user_id) == 0
    assert (await _status(engine, record_id)).status == "scheduled"

    mover = _Mover()
    assert await _sync(engine, mover, user_id) == 1
    assert mover.moved == [f"it-{tag}-mesh"]
    assert (await _status(engine, record_id)).status == "published"


async def test_una_reserva_moving_vigente_no_se_roba(engine, ctx):
    tag, user_id = ctx
    record_id = await _published_import(engine, tag, user_id, status="moving", age=timedelta(minutes=5))
    mover = _Mover()

    assert await _sync(engine, mover, user_id) == 0
    assert mover.moved == []
    assert (await _status(engine, record_id)).status == "moving"


async def test_una_reserva_moving_caducada_se_recupera(engine, ctx):
    tag, user_id = ctx
    record_id = await _published_import(engine, tag, user_id, status="moving", age=timedelta(hours=3))
    mover = _Mover()

    assert await _sync(engine, mover, user_id) == 1
    assert mover.moved == [f"it-{tag}-mesh"]
    assert (await _status(engine, record_id)).status == "published"


# ── IA caída y vuelta a la cola ──────────────────────────────────────────────


async def test_con_la_ia_caida_no_queda_ni_post_ni_registro(engine, ctx, monkeypatch):
    tag, user_id = ctx
    monkeypatch.setattr(job, "_ai_alert_sent_at", NOW)  # sin aviso real
    folder = FolderRef(f"it-{tag}-ia", "IA", datetime(2031, 1, 1, tzinfo=timezone.utc))
    builder = _Builder(tag)

    def down(folder, categories):
        raise AIUnavailableError("modelo retirado")

    builder.build = down
    summary = await _cycle(engine, _Source([folder], threading.Barrier(1)), builder, user_id)

    assert "IA no disponible" in summary
    assert await _count(engine, BlogPost, BlogPost.slug, tag) == 0
    assert await _count(engine, BlogDriveImport, BlogDriveImport.drive_folder_id, tag) == 0


async def test_requeue_copia_y_borra_solo_el_borrador_intacto(engine, ctx, tmp_path):
    tag, user_id = ctx
    async with AsyncSession(engine, expire_on_commit=False) as session:
        for name in ("intacto", "editado"):
            post = BlogPost(title=name, slug=f"it-{tag}-{name}", status="draft", author_id=user_id)
            session.add(post)
            await session.flush()
            session.add(BlogDriveImport(drive_folder_id=f"it-{tag}-{name}", folder_name=name,
                                        status="needs_review", post_id=post.id))
        await session.commit()
        await session.execute(
            update(BlogPost).where(BlogPost.slug == f"it-{tag}-editado")
            .values(updated_at=func.now() + timedelta(minutes=5))
        )
        await session.commit()

    async with AsyncSession(engine, expire_on_commit=False) as session:
        assert await requeue(session, f"it-{tag}-intacto", tmp_path) is None
        assert "editado" in await requeue(session, f"it-{tag}-editado", tmp_path)

    backup = json.loads((tmp_path / f"it-{tag}-intacto.json").read_text(encoding="utf-8"))
    assert backup["post"]["slug"] == f"it-{tag}-intacto" and backup["import"]["status"] == "needs_review"
    assert [p.name for p in tmp_path.iterdir()] == [f"it-{tag}-intacto.json"]
    assert await _count(engine, BlogPost, BlogPost.slug, tag) == 1
    assert await _count(engine, BlogDriveImport, BlogDriveImport.drive_folder_id, tag) == 1
