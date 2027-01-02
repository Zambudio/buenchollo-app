"""Plan, aplicación y vuelta atrás de las portadas contra PostgreSQL real.
Hace COMMIT: solo contra una BD desechable (CI), nunca contra Supabase."""

import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest
import pytest_asyncio
from sqlalchemy import delete, select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

import app.modules.users.domain.models  # noqa: F401
from app.core import events
from app.core.config import get_settings
from app.modules.blog.application.blog_service import BlogPostService
from app.modules.blog.application.scheduler import _publish_due_posts
from app.modules.blog.domain.exceptions import StaleImagesError
from app.modules.blog.domain.models import BlogPost
from app.modules.blog.infrastructure.repository import BlogCategoryRepository, BlogPostRepository
from app.modules.blog_autopublish.application import cover_refresh, publish_guard
from app.modules.blog_autopublish.domain.cover_style import kind_of
from app.modules.blog_autopublish.domain.models import BlogDriveImport
from app.modules.blog_autopublish.domain.editor_doc import product_card
from app.modules.blog_autopublish.domain.ports import AIUnavailableError, CoverGenerationError
from app.modules.blog_autopublish.infrastructure.repository import DriveImportRepository
from app.tests.test_blog_autopublish_builder import FakeCovers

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

# En el futuro: son los más recientes aunque otros tests hayan dejado artículos.
NEWEST = datetime(2100, 1, 1, 9, 0, tzinfo=timezone.utc)
EDITED = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
OLD = "https://cdn/blog-images/vieja-{}.png"
OLD_OG = "articulo - portada-1.png"  # como los artículos antiguos: no es una URL


class Store:
    def __init__(self):
        self.uploads = []

    def upload(self, path, data, content_type):
        self.uploads.append(path)
        return f"https://cdn/blog-images/{path}"


@pytest_asyncio.fixture
async def session():
    engine = create_async_engine(_DB_URL, connect_args={"statement_cache_size": 0})
    async with AsyncSession(engine, expire_on_commit=False) as session:
        yield session
    await engine.dispose()


@pytest_asyncio.fixture
async def posts(session):
    """Tres artículos, del más reciente (programado) al más antiguo."""
    prefix = f"it-covers-{uuid.uuid4().hex[:8]}"
    card = product_card("Cámara X", "https://www.amazon.es/dp/B000000001?tag=t-21", "https://cdn/x.webp")
    entities = [
        BlogPost(
            title=f"Artículo {n}", slug=f"{prefix}-{n}", content={"type": "doc", "content": [card]}, excerpt="E",
            status="published" if n else "scheduled",
            published_at=NEWEST - timedelta(days=n) if n else None, scheduled_for=None if n else NEWEST,
            cover_image_url=OLD.format(n), cover_image_alt=f"vieja {n}", og_image_url=OLD_OG if n == 1 else None,
            updated_at=EDITED,
        )
        for n in range(3)
    ]
    session.add_all(entities)
    await session.commit()
    # Copias sueltas: el rollback de `plan` caduca las entidades de la sesión.
    yield [SimpleNamespace(id=entity.id, slug=entity.slug) for entity in entities]
    await session.execute(delete(BlogPost).where(BlogPost.slug.startswith(prefix)))
    await session.commit()


def _download(url):
    return f"bytes de {url}".encode()


async def _plan(session, posts, directory, covers, **options):
    return await cover_refresh.plan(session, covers, _download, directory, slugs=[p.slug for p in posts], **options)


async def _edit(session, post, **values):
    await session.execute(update(BlogPost).where(BlogPost.id == post.id).values(**values))
    await session.commit()


async def _row(session, post):
    return dict((await session.execute(select(*BlogPost.__table__.columns).where(BlogPost.id == post.id))).one()._mapping)


async def test_simular_aplicar_y_deshacer(session, posts, tmp_path):
    before = [await _row(session, post) for post in posts]
    store, covers = Store(), FakeCovers()

    items = await _plan(session, posts, tmp_path, covers)
    assert [item.slug for item in items] == [post.slug for post in posts], "del más reciente al más antiguo"
    assert [await _row(session, post) for post in posts] == before, "simular no escribe"
    folder = tmp_path / posts[0].slug
    assert (folder / "anterior.webp").read_bytes() == _download(OLD.format(0))
    assert all((folder / f"{kind}.webp").exists() for kind in ("contexto", "detalle", "persona"))
    assert "Cámara X" in covers.briefs[0].context and len(covers.briefs[0].photos) == 1
    assert covers.briefs[1].recent_kinds[0] == "detalle", "sabe qué sale al lado"
    assert posts[2].slug in (tmp_path / "revision.html").read_text(encoding="utf-8")

    await cover_refresh.apply(session, store, tmp_path, skip=[posts[2].slug], choose={posts[0].slug: "persona"})
    after = [await _row(session, post) for post in posts]
    assert [kind_of(row["cover_image_url"]) for row in after] == ["persona", "detalle", None]
    assert after[0]["cover_image_alt"] == "Ilustración de persona"
    assert after[1]["og_image_url"] is None, "para compartir se usa la portada nueva"
    changed = {"cover_image_url", "cover_image_alt", "og_image_url"}
    for old, new in zip(before, after):
        assert {k: v for k, v in old.items() if k not in changed} == {k: v for k, v in new.items() if k not in changed}
    assert len(store.uploads) == 6, "se conservan las tres variantes"

    report = await cover_refresh.apply(session, store, tmp_path, skip=[posts[2].slug])
    assert all(outcome.detail == "nada que cambiar" for outcome in report) and len(store.uploads) == 6
    await cover_refresh.apply(session, store, tmp_path, skip=[posts[2].slug], choose={posts[1].slug: "contexto"})
    assert kind_of((await _row(session, posts[1]))["cover_image_url"]) == "contexto"
    assert len(store.uploads) == 6

    await cover_refresh.undo(session, tmp_path)
    assert [await _row(session, post) for post in posts] == before


async def test_una_simulacion_cortada_sigue_por_donde_iba(session, posts, tmp_path):
    class Dies(FakeCovers):
        def generate(self, brief, job=None):
            if len(self.briefs) == 1:
                raise AIUnavailableError("sin saldo")
            return super().generate(brief, job)

    with pytest.raises(AIUnavailableError):
        await _plan(session, posts, tmp_path, Dies())
    assert [item.slug for item in cover_refresh.read_plan(tmp_path)] == [posts[0].slug]

    covers = FakeCovers()
    assert len(await _plan(session, posts, tmp_path, covers, limit=1)) == 2
    assert len(await _plan(session, posts, tmp_path, covers)) == 3
    assert [brief.slug for brief in covers.briefs] == [posts[1].slug, posts[2].slug], "lo hecho no se paga otra vez"


async def test_el_que_falla_no_se_aplica_y_se_reintenta(session, posts, tmp_path):
    items = await _plan(session, posts[:1], tmp_path, FakeCovers(CoverGenerationError("rechazada")))
    assert "rechazada" in items[0].error
    (outcome,) = await cover_refresh.apply(session, Store(), tmp_path)
    assert outcome.conflict and "rechazada" in outcome.detail
    assert await cover_refresh.apply(session, Store(), tmp_path, skip=[posts[0].slug]) == []
    items = await _plan(session, posts[:1], tmp_path, FakeCovers())
    assert (len(items), items[0].error, items[0].kind) == (1, None, "detalle")


async def test_no_pisa_una_portada_cambiada_a_mano(session, posts, tmp_path):
    post = posts[0]
    await _plan(session, [post], tmp_path, FakeCovers())
    await _edit(session, post, cover_image_url="https://cdn/a-mano.webp")
    (outcome,) = await cover_refresh.apply(session, Store(), tmp_path)
    assert outcome.conflict and "NO se toca" in outcome.detail
    assert (await _row(session, post))["cover_image_url"] == "https://cdn/a-mano.webp"


async def test_sin_slug_solo_entran_los_que_no_tienen_portada_ilustrada(session, posts, tmp_path):
    await _edit(session, posts[0], cover_image_url="https://cdn/blog-images/autopublish/x/portada-persona-ab.webp")
    await _edit(session, posts[1], status="draft")
    items = await cover_refresh.plan(session, FakeCovers(), _download, tmp_path, limit=1)
    assert [item.slug for item in items] == [posts[2].slug]
    items = await cover_refresh.plan(session, FakeCovers(), _download, tmp_path, again=True)
    assert [item.slug for item in items] == [posts[0].slug, posts[2].slug], "con `again`, también el que ya la tiene"


async def test_el_publicador_sabe_que_portadas_hay_al_lado(session, posts):
    await _edit(session, posts[0], cover_image_url="https://cdn/blog-images/autopublish/x/portada-persona-ab.webp")
    recent = await DriveImportRepository(session).recent_covers()
    assert [(cover.kind, cover.alt) for cover in recent[:2]] == [("persona", "vieja 0"), (None, "vieja 1")]


# ── revisión de la #268 ───────────────────────────────────────────────────────


async def test_un_corte_entre_la_subida_y_el_plan_no_duplica_ni_pierde_el_deshacer(session, posts, tmp_path, monkeypatch):
    post, store = posts[0], Store()
    before = await _row(session, post)
    await _plan(session, [post], tmp_path, FakeCovers())
    real, writes = cover_refresh._write_plan, []

    def dies(directory, items):
        writes.append(1)
        if len(writes) == 2:  # tras la primera subida
            raise KeyboardInterrupt
        real(directory, items)

    monkeypatch.setattr(cover_refresh, "_write_plan", dies)
    with pytest.raises(KeyboardInterrupt):
        await cover_refresh.apply(session, store, tmp_path)
    monkeypatch.setattr(cover_refresh, "_write_plan", real)
    await session.rollback()

    await cover_refresh.apply(session, store, tmp_path)
    assert len(store.uploads) == 4 and len(set(store.uploads)) == 3, "la repetida lleva el mismo nombre"
    await cover_refresh.undo(session, tmp_path)
    assert await _row(session, post) == before


def _panel(session):
    return BlogPostService(BlogPostRepository(session), BlogCategoryRepository(session))


def _images(row):
    return {key: row[key] for key in ("cover_image_url", "cover_image_alt", "og_image_url")}


@pytest.mark.parametrize("opened_before", ["aplicar", "deshacer"])
async def test_un_formulario_abierto_antes_no_devuelve_la_otra_portada(session, posts, tmp_path, opened_before):
    post = posts[1]
    await _plan(session, [post], tmp_path, FakeCovers())
    if opened_before == "deshacer":
        await cover_refresh.apply(session, Store(), tmp_path)
    seen = _images(await _row(session, post))
    if opened_before == "aplicar":
        await cover_refresh.apply(session, Store(), tmp_path)
    else:
        await cover_refresh.undo(session, tmp_path)
    current = _images(await _row(session, post))
    assert current != seen
    panel = _panel(session)

    # La pestaña con la web anterior lo envía todo y no dice qué vio; la nueva, lo que cambia.
    for data, images in ((seen, None), ({"cover_image_alt": "editado"}, seen), ({"og_image_url": "https://x/o.png"}, seen)):
        with pytest.raises(StaleImagesError):
            await panel.update_post(post.id, {"title": "Otro título", **data}, images)
        await session.rollback()
    await panel.update_post(post.id, {"title": "Otro título"})
    await session.commit()
    row = await _row(session, post)
    assert (row["title"], _images(row)) == ("Otro título", current)

    await panel.update_post(post.id, {"cover_image_alt": "editado"}, current)
    await session.commit()
    assert (await _row(session, post))["cover_image_alt"] == "editado"


@pytest_asyncio.fixture
async def alerts(monkeypatch):
    sent = []

    async def publish(event):
        sent.append(event.text)

    monkeypatch.setattr(events, "publish", publish)
    return sent


async def test_el_programado_con_la_portada_antigua_espera_y_los_demas_salen(session, posts, alerts):
    """`posts`: [0] del publicador con la antigua, [1] del publicador ya ilustrada, [2] hecho a mano."""
    base = "https://cdn/blog-images/autopublish/x/"
    past = datetime.now(timezone.utc) - timedelta(minutes=1)
    for post, cover in zip(posts, ("portada-ab12cd34ef.webp", "portada-persona-ab.webp", "portada-ab12cd34ef.webp")):
        await _edit(session, post, status="scheduled", scheduled_for=past, published_at=None, cover_image_url=base + cover)
    records = [
        BlogDriveImport(drive_folder_id=f"{post.slug}-dir", folder_name="x", status="scheduled", post_id=post.id,
                        missing=[], notes=[])
        for post in posts[:2]
    ]
    session.add_all(records)
    await session.commit()

    async def run():
        ours = {post.id for post in posts}
        repo = BlogPostRepository(session)
        due = repo.get_due_scheduled

        async def only_ours():
            return [post for post in await due() if post.id in ours]

        repo.get_due_scheduled = only_ours
        await _publish_due_posts(repo, publish_guard.OldCoverGuard())
        await session.commit()
        return [(await _row(session, post))["status"] for post in posts]

    try:
        assert await run() == ["scheduled", "published", "published"]
        assert await run() == ["scheduled", "published", "published"]
        assert len(alerts) == 1 and posts[0].slug in alerts[0], "un aviso, no uno cada cinco minutos"
        await _edit(session, posts[0], cover_image_url=base + "portada-detalle-ab.webp")
        assert await run() == ["published"] * 3
    finally:
        await session.execute(delete(BlogDriveImport).where(BlogDriveImport.id.in_([record.id for record in records])))
        await session.commit()


async def _publisher_post(session, post, cover):
    past = datetime.now(timezone.utc) - timedelta(minutes=1)
    await _edit(session, post, status="scheduled", scheduled_for=past, published_at=None, cover_image_url=cover)
    session.add(BlogDriveImport(
        drive_folder_id=f"{post.slug}-dir", folder_name="x", status="scheduled", post_id=post.id, missing=[], notes=[],
    ))
    await session.commit()


@pytest.mark.parametrize("meanwhile", ["portada", "aplazado"])
async def test_lo_que_cambia_tras_leerlo_el_worker_se_respeta(session, posts, alerts, meanwhile):
    """Un `covers --undo` (o el panel) confirma entre la lectura de los programados y la publicación."""
    base, post = "https://cdn/blog-images/autopublish/x/", posts[0]
    await _publisher_post(session, post, base + "portada-persona-ab.webp")
    repo = BlogPostRepository(session)
    due = repo.get_due_scheduled
    other_engine = create_async_engine(_DB_URL, connect_args={"statement_cache_size": 0})

    async def read_then_change():
        found = [entity for entity in await due() if entity.id == post.id]
        async with AsyncSession(other_engine) as other:
            await _edit(other, post, **(
                {"cover_image_url": base + "portada-ab12cd34ef.webp"} if meanwhile == "portada"
                else {"scheduled_for": NEWEST}
            ))
        return found

    repo.get_due_scheduled = read_then_change
    try:
        assert await _publish_due_posts(repo, publish_guard.OldCoverGuard()) == 0
        await session.commit()
        assert (await _row(session, post))["status"] == "scheduled"
        assert len(alerts) == (1 if meanwhile == "portada" else 0)
    finally:
        await other_engine.dispose()
        await session.execute(delete(BlogDriveImport).where(BlogDriveImport.post_id == post.id))
        await session.commit()


async def test_la_portada_no_cambia_entre_la_comprobacion_y_la_publicacion(session, posts, alerts):
    base, post = "https://cdn/blog-images/autopublish/x/", posts[0]
    await _publisher_post(session, post, base + "portada-persona-ab.webp")
    other_engine = create_async_engine(_DB_URL, connect_args={"statement_cache_size": 0})

    class Meanwhile(publish_guard.OldCoverGuard):
        async def holds(self, session, due):
            held = await super().holds(session, due)
            async with AsyncSession(other_engine) as other:
                await other.execute(text("SET LOCAL lock_timeout = '200ms'"))
                with pytest.raises(DBAPIError, match="lock timeout"):
                    await _edit(other, post, cover_image_url=base + "portada-ab12cd34ef.webp")
            return held

    repo = BlogPostRepository(session)
    due = repo.get_due_scheduled

    async def only_ours():
        return [entity for entity in await due() if entity.id == post.id]

    repo.get_due_scheduled = only_ours
    try:
        assert await _publish_due_posts(repo, Meanwhile()) == 1
        await session.commit()
    finally:
        await other_engine.dispose()
        await session.execute(delete(BlogDriveImport).where(BlogDriveImport.post_id == post.id))
        await session.commit()


@pytest.mark.parametrize("when", ["antes de cerrar el plan", "despues"])
async def test_un_archivo_a_medias_no_se_publica(session, posts, tmp_path, monkeypatch, when):
    post, store = posts[0], Store()
    before = await _row(session, post)
    file = tmp_path / post.slug / "detalle.webp"
    if when == "despues":
        await _plan(session, [post], tmp_path, FakeCovers())
        file.write_bytes(b"RIFF")
        (outcome,) = await cover_refresh.apply(session, store, tmp_path)
        assert outcome.conflict and "detalle" in outcome.detail
        assert store.uploads == [] and await _row(session, post) == before
        return

    def dies(*_args):
        raise KeyboardInterrupt

    with monkeypatch.context() as patch, pytest.raises(KeyboardInterrupt):
        patch.setattr(cover_refresh, "_write_plan", dies)
        await _plan(session, [post], tmp_path, FakeCovers())
    paid = file.read_bytes()
    await session.rollback()
    await _plan(session, [post], tmp_path, FakeCovers())
    uploaded = []
    store.upload = lambda path, data, _type: uploaded.append(data) or f"https://cdn/blog-images/{path}"
    await cover_refresh.apply(session, store, tmp_path)
    assert paid in uploaded and all(data[:4] == b"\x89PNG" and len(data) > 50 for data in uploaded)
