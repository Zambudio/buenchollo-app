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
import importlib
import threading
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest
import pytest_asyncio
from sqlalchemy import delete, event, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core import events
from app.core.config import get_settings
from app.modules.blog.application.scheduler import _publish_due_posts
from app.modules.blog.domain.models import BlogCategory, BlogPost
from app.modules.blog.infrastructure import repository as blog_repository
from app.modules.blog_autopublish.application import job
from app.modules.blog_autopublish.application import requeue as requeue_module
from app.modules.blog_autopublish.application import service as service_module
from app.modules.blog_autopublish.application.builder import ArticleBuilder, BuiltArticle
from app.modules.blog_autopublish.application.job import run_cycle
from app.modules.blog_autopublish.application.requeue import BackupError, each, requeue, restore, row_values
from app.modules.blog_autopublish.application.service import AutopublishService
from app.modules.blog_autopublish.domain.article import Article, ArticleMeta
from app.modules.blog_autopublish.domain.calendar import TIMEZONE, publish_at
from app.modules.blog_autopublish.domain.models import ALERT_KEY, IMPORT_STATUSES, BlogDriveImport
from app.modules.blog_autopublish.domain.ports import AIUnavailableError, AmazonCandidate, FolderRef
from app.modules.blog_autopublish.infrastructure import cover_job, factory
from app.modules.blog_autopublish.infrastructure.repository import DriveImportRepository
from app.modules.users.domain.models import Profile
from app.tests import test_blog_autopublish_builder as fakes
from scripts import blog_autopublish as cli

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

    def build(self, folder, categories, recent=()):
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


async def test_si_falla_se_libera_la_reserva_y_se_reintenta(engine, ctx, alerts):
    tag, user_id = ctx
    folder = FolderRef(f"it-{tag}-ssd", "SSD", datetime(2031, 1, 1, tzinfo=timezone.utc))
    barrier = threading.Barrier(1)

    await _cycle(engine, _Source([folder], barrier), _Builder(tag, fail=True), user_id)
    assert await _count(engine, BlogDriveImport, BlogDriveImport.drive_folder_id, tag) == 0

    await _cycle(engine, _Source([folder], barrier), _Builder(tag), user_id)
    assert await _count(engine, BlogPost, BlogPost.slug, tag) == 1
    assert await _count(engine, BlogDriveImport, BlogDriveImport.drive_folder_id, tag) == 1


async def _claimed(engine, folder_id, age):
    """Reserva de una pasada que ya no da señales desde hace `age`."""
    async with AsyncSession(engine) as session:
        await DriveImportRepository(session).claim(folder_id, "Reservada", publish_at(NOW.astimezone(TIMEZONE).date()))
        await _age(session, folder_id, age)


async def _age(session, folder_id, age):
    await session.execute(
        update(BlogDriveImport).where(BlogDriveImport.drive_folder_id == folder_id).values(updated_at=func.now() - age)
    )
    await session.commit()


async def test_la_pasada_siguiente_recupera_la_carpeta_de_una_que_murio(engine, ctx):
    """Muerta a las :10, la pasada de las :40 publica ese mismo día."""
    tag, user_id = ctx
    folder = FolderRef(f"it-{tag}-reinicio", "Reinicio", datetime(2031, 1, 1, tzinfo=timezone.utc))
    await _claimed(engine, folder.id, timedelta(minutes=31))

    summary = await _cycle(engine, _Source([folder], threading.Barrier(1)), _Builder(tag), user_id)

    assert "programado" in summary or "sin artículo completo" in summary, summary
    assert await _count(engine, BlogPost, BlogPost.slug, tag) == 1


async def test_una_importacion_larga_renueva_su_reserva_y_nadie_la_pisa(engine, ctx, monkeypatch):
    tag, user_id = ctx
    folder = FolderRef(f"it-{tag}-larga", "Larga", datetime(2031, 1, 1, tzinfo=timezone.utc))
    monkeypatch.setattr(service_module, "CLAIM_RENEWAL", timedelta(milliseconds=100))
    started, finish = threading.Event(), threading.Event()

    class Slow(_Builder):
        def build(self, folder, categories, recent=()):
            started.set()
            finish.wait(20)
            return super().build(folder, categories)

    slow, other = Slow(tag), _Builder(tag)
    running = asyncio.create_task(_cycle(engine, _Source([folder], threading.Barrier(1)), slow, user_id))
    try:
        await asyncio.to_thread(started.wait, 20)
        async with AsyncSession(engine) as session:
            await _age(session, folder.id, timedelta(hours=3))
        for _ in range(100):
            async with AsyncSession(engine) as session:
                if folder.id in await DriveImportRepository(session).known_folder_ids():
                    break
            await asyncio.sleep(0.05)
        else:
            pytest.fail("la reserva no se ha renovado")
        async with AsyncSession(engine, expire_on_commit=False) as session:
            result = await AutopublishService(session, None, other, user_id).import_folder(folder, None)
        assert result.status == "busy"
    finally:
        finish.set()
        await running

    assert (slow.builds, other.builds) == (1, 0)
    assert await _count(engine, BlogPost, BlogPost.slug, tag) == 1


async def test_un_corte_al_renovar_no_tira_la_importacion(engine, ctx, monkeypatch):
    tag, user_id = ctx
    folder = FolderRef(f"it-{tag}-corte", "Corte", datetime(2031, 1, 1, tzinfo=timezone.utc))
    monkeypatch.setattr(service_module, "CLAIM_RENEWAL", timedelta(milliseconds=20))
    tried = threading.Event()

    async def broken(self, folder_id):
        tried.set()
        raise OSError("corte")

    monkeypatch.setattr(DriveImportRepository, "renew_claim", broken)

    class Slow(_Builder):
        def build(self, folder, categories, recent=()):
            assert tried.wait(20)
            return super().build(folder, categories)

    await _cycle(engine, _Source([folder], threading.Barrier(1)), Slow(tag), user_id)
    assert await _count(engine, BlogPost, BlogPost.slug, tag) == 1


async def test_una_carpeta_mala_no_impide_importar_la_siguiente(engine, ctx, alerts):
    tag, user_id = ctx
    folders = [FolderRef(f"it-{tag}-{name}", name, datetime(2031, 1, day, tzinfo=timezone.utc))
               for day, name in ((1, "mala"), (2, "buena"))]

    class Picky(_Builder):
        def build(self, folder, categories, recent=()):
            if folder.name == "mala":
                raise RuntimeError("algo de esta carpeta")
            return super().build(folder, categories)

    await _cycle(engine, _Source(folders, threading.Barrier(1)), Picky(tag), user_id)

    async with AsyncSession(engine) as session:
        known = await DriveImportRepository(session).known_folder_ids()
    assert folders[1].id in known and folders[0].id not in known, "la mala sigue en la cola"
    assert await _count(engine, BlogPost, BlogPost.slug, tag) == 1
    assert any("«mala»: RuntimeError" in text for text in alerts)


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


async def test_una_carpeta_duplicada_no_se_archiva_sola(engine, ctx):
    tag, user_id = ctx
    record_id = await _published_import(engine, tag, user_id, status="duplicate")
    mover = _Mover()

    assert await _sync(engine, mover, user_id) == 0
    assert mover.moved == [] and (await _status(engine, record_id)).status == "duplicate"


async def test_mover_lo_publicado_no_lee_los_articulos(engine, ctx):
    """Cada borrador pendiente se mira cada hora: solo hace falta su estado (ADR-028)."""
    tag, user_id = ctx
    await _published_import(engine, tag, user_id)
    seen = []
    event.listen(engine.sync_engine, "before_cursor_execute", lambda *args: seen.append(args[2]))

    assert await _sync(engine, _Mover(), user_id) == 1
    assert any("blog_posts" in sql for sql in seen) and not any("blog_posts.content" in sql for sql in seen)


# ── IA caída: un solo aviso ──────────────────────────────────────────────────


@pytest_asyncio.fixture
async def alerts(engine, monkeypatch):
    sent = []

    async def publish(event):
        sent.append(event.text)

    monkeypatch.setattr(events, "publish", publish)

    async def clean():
        async with AsyncSession(engine) as session:
            await DriveImportRepository(session).clear_alert()

    await clean()
    yield sent
    await clean()


class _DownBuilder(_Builder):
    def build(self, folder, categories, recent=()):
        raise AIUnavailableError("modelo-x: HTTP 404 model_not_found")


def _outage_source(tag):
    folder = FolderRef(f"it-{tag}-ia", "IA", datetime(2031, 1, 1, tzinfo=timezone.utc))
    return _Source([folder], threading.Barrier(1))


async def test_con_la_ia_caida_no_queda_ni_post_ni_carpeta_registrada(engine, ctx, alerts):
    tag, user_id = ctx
    summary = await _cycle(engine, _outage_source(tag), _DownBuilder(tag), user_id)

    assert "la IA no funciona" in summary
    assert await _count(engine, BlogPost, BlogPost.slug, tag) == 0
    assert await _count(engine, BlogDriveImport, BlogDriveImport.drive_folder_id, tag) == 0
    assert len(alerts) == 1 and "model_not_found" in alerts[0]


async def test_un_reinicio_o_un_run_job_no_repiten_el_aviso(engine, ctx, alerts):
    """Cada pasada abre su sesión y no comparte memoria con la anterior."""
    tag, user_id = ctx
    await _cycle(engine, _outage_source(tag), _DownBuilder(tag), user_id)
    importlib.reload(job)
    async with AsyncSession(engine, expire_on_commit=False) as session:
        source = _outage_source(tag)
        await job.run_cycle(AutopublishService(session, source, _DownBuilder(tag), user_id), source, NOW + timedelta(hours=5))
    assert len(alerts) == 1


async def test_procesos_a_la_vez_mandan_un_solo_aviso(engine, alerts):
    async def claim(moment):
        async with AsyncSession(engine) as session:
            return await DriveImportRepository(session).claim_alert("la IA", "caída", moment, timedelta(hours=24))

    assert sorted(await asyncio.gather(*(claim(NOW) for _ in range(5)))) == [False] * 4 + [True]
    assert not await claim(NOW + timedelta(hours=23))
    # El recordatorio también lo gana uno solo.
    later = NOW + timedelta(hours=25)
    assert sorted(await asyncio.gather(*(claim(later) for _ in range(5)))) == [False] * 4 + [True]


async def test_si_ahora_falla_otra_cosa_se_avisa_enseguida(engine, alerts):
    async def claim(what, moment):
        async with AsyncSession(engine) as session:
            return await DriveImportRepository(session).claim_alert(what, "caída", moment, timedelta(hours=24))

    assert await claim("la IA", NOW)
    assert await claim("el quitafondos", NOW + timedelta(hours=1))
    assert not await claim("el quitafondos", NOW + timedelta(hours=2))


async def test_al_recuperarse_la_ia_se_olvida_la_caida(engine, ctx, alerts):
    tag, user_id = ctx
    await _cycle(engine, _outage_source(tag), _DownBuilder(tag), user_id)
    await _cycle(engine, _outage_source(tag), _Builder(tag), user_id)
    async with AsyncSession(engine) as session:
        assert await DriveImportRepository(session).claim_alert("la IA", "otra", NOW, timedelta(hours=24))


async def test_el_aviso_no_es_una_carpeta_en_ninguna_consulta(engine, ctx, alerts, monkeypatch, capsys, tmp_path):
    """Cola, contadores, `status` y `requeue` se comportan igual con el aviso
    guardado que sin él."""
    tag, user_id = ctx
    folder_id, _ = await _draft(engine, tag, user_id)

    async def snapshot():
        async with AsyncSession(engine) as session:
            repo = DriveImportRepository(session)
            return (
                await repo.known_folder_ids(),
                [r.drive_folder_id for r in await repo.list_recent()],
                {s: [r.drive_folder_id for r in await repo.list_by_status((s,))] for s in IMPORT_STATUSES},
            )

    async def status_output():
        # El comando `status` de verdad, con la sesión de la BD de prueba.
        @asynccontextmanager
        async def session_for(_settings):
            async with AsyncSession(engine) as session:
                yield session

        monkeypatch.setattr(cli, "job_session", session_for)
        await cli._status()
        return capsys.readouterr().out

    before, printed = await snapshot(), await status_output()
    async with AsyncSession(engine) as session:
        assert await DriveImportRepository(session).claim_alert("la IA", "caída", NOW, timedelta(hours=24))
    async with AsyncSession(engine) as session:
        stored = await session.scalar(select(func.count()).where(BlogDriveImport.drive_folder_id == ALERT_KEY))
    assert stored == 1, "el aviso está guardado"

    assert folder_id in before[0] and folder_id in before[1]
    assert await snapshot() == before
    assert await status_output() == printed and "aviso" not in printed

    # `requeue` no lo borra (se perdería el control de avisos) ni hace copia.
    assert "aviso" in await _requeue(engine, ALERT_KEY, tmp_path)
    assert not list(tmp_path.iterdir())
    async with AsyncSession(engine) as session:
        assert not await DriveImportRepository(session).claim_alert("la IA", "caída", NOW, timedelta(hours=24))


async def test_el_aviso_guardado_no_cambia_los_pendientes_de_la_cola(engine, ctx, alerts, monkeypatch):
    tag, user_id = ctx
    seen = []
    monkeypatch.setattr(job, "publishes_today", lambda day, pending: seen.append(pending) or False)
    # Una carpeta que se llamara como la fila técnica también contaría.
    created = datetime(2031, 1, 1, tzinfo=timezone.utc)
    folders = [FolderRef(f"it-{tag}-a", "A", created), FolderRef(ALERT_KEY, "B", created)]
    for _ in range(2):
        source = _Source(folders, threading.Barrier(1))
        async with AsyncSession(engine, expire_on_commit=False) as session:
            await job.run_cycle(AutopublishService(session, source, _Builder(tag), user_id), source, NOW)
            await DriveImportRepository(session).claim_alert("la IA", "caída", NOW, timedelta(hours=24))
    assert seen == [2, 2]


# ── vuelta a la cola y restauración ──────────────────────────────────────────


async def _draft(engine, tag, user_id, name="borrador"):
    """Un borrador creado por el propio publicador (misma transacción que su registro)."""
    folder = FolderRef(f"it-{tag}-{name}", name, datetime(2031, 1, 1, tzinfo=timezone.utc))
    async with AsyncSession(engine, expire_on_commit=False) as session:
        service = AutopublishService(session, None, _Builder(tag), user_id)
        result = await service.import_folder(folder, None)
        await session.commit()
    return folder.id, result.post_id


async def _requeue(engine, folder_id, path, **kwargs):
    async with AsyncSession(engine, expire_on_commit=False) as session:
        return await requeue(session, folder_id, path, **kwargs)


async def _restore(engine, path):
    async with AsyncSession(engine, expire_on_commit=False) as session:
        return await restore(session, path)


async def _rows(engine, folder_id):
    async with AsyncSession(engine) as session:
        record = (await session.execute(
            select(BlogDriveImport).where(BlogDriveImport.drive_folder_id == folder_id))).scalar_one_or_none()
        post = await session.get(BlogPost, record.post_id) if record and record.post_id else None
        return row_values(record) if record else None, row_values(post) if post else None


async def test_requeue_y_restaurar_deja_todo_como_estaba(engine, ctx, tmp_path):
    tag, user_id = ctx
    folder_id, post_id = await _draft(engine, tag, user_id)
    before = await _rows(engine, folder_id)

    assert await _requeue(engine, folder_id, tmp_path, dry_run=True) is None
    assert await _rows(engine, folder_id) == before and not list(tmp_path.iterdir()), "el ensayo no toca nada"

    assert await _requeue(engine, folder_id, tmp_path) is None
    assert await _rows(engine, folder_id) == (None, None)
    assert await _count(engine, BlogPost, BlogPost.slug, tag) == 0
    [backup] = tmp_path.iterdir()
    assert before[0]["id"] in backup.name and post_id in backup.name

    assert await _restore(engine, backup) is None
    assert await _rows(engine, folder_id) == before
    assert "ya existe" in await _restore(engine, backup)


async def test_si_se_corta_entre_la_copia_y_el_commit_se_puede_repetir(engine, ctx, tmp_path, monkeypatch):
    tag, user_id = ctx
    folder_id, _ = await _draft(engine, tag, user_id)

    async def crash(self):
        raise RuntimeError("proceso cortado")

    with monkeypatch.context() as patch:
        patch.setattr(AsyncSession, "commit", crash)
        with pytest.raises(RuntimeError):
            await _requeue(engine, folder_id, tmp_path)
    assert len(list(tmp_path.iterdir())) == 1
    assert (await _rows(engine, folder_id))[1] is not None, "la base de datos no se tocó"

    assert await _requeue(engine, folder_id, tmp_path) is None
    assert await _rows(engine, folder_id) == (None, None)


async def test_una_copia_que_no_coincide_para_el_borrado(engine, ctx, tmp_path):
    tag, user_id = ctx
    folder_id, _ = await _draft(engine, tag, user_id)
    await _requeue(engine, folder_id, tmp_path)
    [backup] = tmp_path.iterdir()
    await _restore(engine, backup)
    backup.write_text("{", encoding="utf-8")

    with pytest.raises(BackupError):
        await _requeue(engine, folder_id, tmp_path)
    assert (await _rows(engine, folder_id))[1] is not None
    with pytest.raises(BackupError):
        await _restore(engine, backup)


@pytest.mark.parametrize("case", ["valido", "ausente", "no elegible", "copia fallida", "ensayo", "disco"])
async def test_requeue_solo_devuelve_los_intentos_de_portada_si_vuelve_a_la_cola(
    engine, ctx, tmp_path, monkeypatch, case
):
    tag, user_id = ctx
    folder_id = f"it-{tag}-ausente"
    if case != "ausente":
        folder_id, _ = await _draft(engine, tag, user_id)
    if case == "no elegible":
        async with AsyncSession(engine) as session:
            await session.execute(
                update(BlogDriveImport).where(BlogDriveImport.drive_folder_id == folder_id).values(status="scheduled")
            )
            await session.commit()
    covers, backups = tmp_path / "portadas", tmp_path / "copias"
    with cover_job.open_cover_job(covers, folder_id, "articulo") as paid:
        paid.spend("persona", 2)
    if case == "copia fallida":
        backups.write_text("no es una carpeta", encoding="utf-8")
    if case == "disco":
        monkeypatch.setattr(cover_job.CoverJob, "allow_retry", lambda self: (_ for _ in ()).throw(OSError("disco")))
    monkeypatch.setattr(factory, "COVER_DIR", covers)
    before = await _rows(engine, folder_id)

    args = SimpleNamespace(drive_folder_id=[folder_id], backup_dir=str(backups), dry_run=case == "ensayo")
    code = await cli._requeue(args)

    assert code == (1 if case in ("copia fallida", "disco") else 0)
    with cover_job.open_cover_job(covers, folder_id, "articulo") as paid:
        assert paid.paints == ({} if case == "valido" else {"persona": 2})
    assert await _rows(engine, folder_id) == ((None, None) if case == "valido" else before)


async def test_una_edicion_inmediata_no_se_confunde_con_un_borrador_intacto(engine, ctx, tmp_path):
    """Aunque `updated_at` no cambie nada: lo escribió otra transacción."""
    tag, user_id = ctx
    folder_id, post_id = await _draft(engine, tag, user_id)
    async with AsyncSession(engine) as session:
        await session.execute(
            update(BlogPost).where(BlogPost.id == post_id)
            .values(title="Editado por el dueño", updated_at=BlogPost.created_at)
        )
        await session.commit()

    assert "editado" in await _requeue(engine, folder_id, tmp_path)
    assert (await _rows(engine, folder_id))[1]["title"] == "Editado por el dueño"
    assert not list(tmp_path.iterdir())


async def test_no_se_restaura_encima_de_una_carpeta_ya_reimportada(engine, ctx, tmp_path):
    tag, user_id = ctx
    folder_id, _ = await _draft(engine, tag, user_id)
    await _requeue(engine, folder_id, tmp_path)
    [backup] = tmp_path.iterdir()
    await _draft(engine, tag, user_id)
    after = await _rows(engine, folder_id)

    assert "ya existe" in await _restore(engine, backup)
    assert await _rows(engine, folder_id) == after


async def test_un_lote_sigue_aunque_falle_un_elemento(engine, ctx, tmp_path, monkeypatch):
    tag, user_id = ctx
    ids = [(await _draft(engine, tag, user_id, name))[0] for name in ("uno", "dos", "tres")]
    original = requeue_module._write_backup

    def broken(path, record, post):
        if record["drive_folder_id"] == ids[1]:
            raise OSError("disco lleno")
        original(path, record, post)

    monkeypatch.setattr(requeue_module, "_write_backup", broken)
    async with AsyncSession(engine, expire_on_commit=False) as session:
        outcomes = await each(ids, lambda item: requeue(session, item, tmp_path), session)

    assert [o.ok for o in outcomes] == [True, False, True] and "disco lleno" in outcomes[1].detail
    assert [(await _rows(engine, i))[0] is None for i in ids] == [True, False, True]


# ── mínimo de productos válidos: del Markdown al job que publica ─────────────

_WEATHER = """* **Título SEO:** Mejores estaciones meteorológicas
* **Descripción SEO:** Tres estaciones WiFi.
* **Extracto:** Comparamos tres estaciones.
* **Categoría:** Categoría {tag}
* **Slug:** it-{tag}-estaciones
* **Tags:** estaciones
* **Alt de portada:** Una estación

# Mejores estaciones meteorológicas WiFi de 2026

Hemos comparado tres modelos.
""" + "".join(f"""
### {name}: {reason}

Análisis de {name}.

**Ventajas:**

- Ventaja de {name}.

**A tener en cuenta:**

- Pega de {name}.
""" for name, reason in (("Bresser", "completa"), ("Netatmo", "modular"), ("Ecowitt", "ampliable"))) + """
## Conclusión

Bresser para empezar; Ecowitt para ampliar.
"""


class _WeatherSource(fakes.FakeSource):
    def __init__(self, tag):
        super().__init__()
        self.files["md"] = _WEATHER.format(tag=tag).encode()
        self.folder = FolderRef(f"it-{tag}-estaciones", "Estaciones", datetime(2031, 1, 1, tzinfo=timezone.utc))

    def list_pending_folders(self):
        return [self.folder]


class _WeatherCatalog(fakes.FakeCatalog):
    """Solo están en Amazon.es los productos indicados; no hay sustitutos."""

    def __init__(self, available):
        self.LISTINGS = {
            name: [AmazonCandidate(f"B0{name.upper()}", f"{name} estación", f"https://m.media-amazon.com/{name}.jpg")]
            for name in available
        }


async def _import_weather(engine, tag, user_id, available):
    """Una pasada del job con el builder real. Devuelve el servicio de una pasada nueva."""
    source = _WeatherSource(tag)
    builder = ArticleBuilder(source, _WeatherCatalog(available), fakes.FakeRemover(), fakes.FakeStore(),
                             fakes.FakeAssistant(substitute=False), fakes.FakeCovers())
    async with AsyncSession(engine, expire_on_commit=False) as session:
        session.add(BlogCategory(name=f"Categoría {tag}", slug=f"it-{tag}-categoria"))
        await session.commit()
    async with AsyncSession(engine, expire_on_commit=False) as session:
        await run_cycle(AutopublishService(session, source, builder, user_id), source, NOW)
        await session.commit()
    return source, builder


async def _next_day(engine, source, builder, user_id, monkeypatch):
    """Al día siguiente: el job que publica lo programado, otra pasada del
    publicador y un `import --schedule` de la misma carpeta."""
    later = NOW + timedelta(days=1)

    class Tomorrow(datetime):
        @classmethod
        def now(cls, tz=None):
            return later

    monkeypatch.setattr(blog_repository, "datetime", Tomorrow)
    async with AsyncSession(engine, expire_on_commit=False) as session:
        await _publish_due_posts(blog_repository.BlogPostRepository(session))
        await session.commit()
        service = AutopublishService(session, source, builder, user_id)
        await run_cycle(service, source, later)
        again = await service.import_folder(source.folder, later + timedelta(days=1))
        await session.commit()
    return again.status


async def _weather_rows(engine, tag):
    async with AsyncSession(engine) as session:
        post = (await session.execute(select(BlogPost).where(BlogPost.slug == f"it-{tag}-estaciones"))).scalar_one()
        record = (await session.execute(
            select(BlogDriveImport).where(BlogDriveImport.drive_folder_id == f"it-{tag}-estaciones")
        )).scalar_one()
        return post, record


@pytest_asyncio.fixture
async def weather_category(engine, ctx):
    yield
    async with AsyncSession(engine) as session:
        await session.execute(delete(BlogCategory).where(BlogCategory.slug == f"it-{ctx[0]}-categoria"))
        await session.commit()


async def test_con_un_solo_valido_conserva_el_texto_lo_dice_y_nada_lo_publica(
    engine, weather_category, ctx, alerts, monkeypatch
):
    tag, user_id = ctx
    source, builder = await _import_weather(engine, tag, user_id, ["Bresser"])
    post, record = await _weather_rows(engine, tag)

    assert (post.status, post.scheduled_for, record.status, record.scheduled_for) == ("draft", None, "needs_review", None)
    text = "\n".join(fakes._texts(post.content))
    for name in ("Bresser", "Netatmo", "Ecowitt"):
        assert f"Análisis de {name}." in text and f"Ventaja de {name}." in text
    cards = [n["attrs"]["name"] for n in post.content["content"] if n["type"] == "productRecommendation"]
    assert cards == ["Bresser"]

    # Lo único que falta son los productos: nada más lo retiene en borrador.
    kept = "no está en Amazon.es y no hay sustituto; su texto se conserva sin ficha de compra"
    assert record.missing == [
        f"Producto «Netatmo»: {kept}",
        f"Producto «Ecowitt»: {kept}",
        "Productos válidos: 1 de 3. Con menos de 2 el artículo se queda en borrador",
    ]
    assert not any("se quita" in n for n in record.notes)
    assert len(alerts) == 1 and all(item in alerts[0] for item in record.missing)

    assert await _next_day(engine, source, builder, user_id, monkeypatch) == "busy"
    post, record = await _weather_rows(engine, tag)
    assert (post.status, post.scheduled_for, post.published_at) == ("draft", None, None)
    assert record.status == "needs_review"
    assert len(alerts) == 1


async def test_con_exactamente_dos_validos_se_poda_y_se_publica(engine, weather_category, ctx, alerts, monkeypatch):
    tag, user_id = ctx
    source, builder = await _import_weather(engine, tag, user_id, ["Bresser", "Netatmo"])
    post, record = await _weather_rows(engine, tag)

    assert (post.status, record.status, record.missing) == ("scheduled", "scheduled", [])
    text = "\n".join(fakes._texts(post.content))
    assert "Análisis de Bresser." in text and "Análisis de Netatmo." in text
    assert "de Ecowitt." not in text
    assert any("Ecowitt" in n and "se quita" in n for n in record.notes)
    assert not any("se conserva" in n for n in record.notes) and not alerts

    # El mismo «día siguiente» que no toca el borrador sí publica este.
    source.move_to_published = lambda folder_id: None
    await _next_day(engine, source, builder, user_id, monkeypatch)
    post, _ = await _weather_rows(engine, tag)
    assert post.status == "published"
