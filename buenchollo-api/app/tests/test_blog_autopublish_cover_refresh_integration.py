"""Plan, aplicación y vuelta atrás de las portadas contra PostgreSQL real.
Hace COMMIT: solo contra una BD desechable (CI), nunca contra Supabase."""

import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest
import pytest_asyncio
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

import app.modules.users.domain.models  # noqa: F401
from app.core.config import get_settings
from app.modules.blog.domain.models import BlogPost
from app.modules.blog_autopublish.application import cover_refresh
from app.modules.blog_autopublish.domain.cover_style import kind_of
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
    assert all("nada que cambiar" in line for line in report) and len(store.uploads) == 6
    await cover_refresh.apply(session, store, tmp_path, skip=[posts[2].slug], choose={posts[1].slug: "contexto"})
    assert kind_of((await _row(session, posts[1]))["cover_image_url"]) == "contexto"
    assert len(store.uploads) == 6

    await cover_refresh.undo(session, tmp_path)
    assert [await _row(session, post) for post in posts] == before


async def test_una_simulacion_cortada_sigue_por_donde_iba(session, posts, tmp_path):
    class Dies(FakeCovers):
        def generate(self, brief):
            if len(self.briefs) == 1:
                raise AIUnavailableError("sin saldo")
            return super().generate(brief)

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
    assert await cover_refresh.apply(session, Store(), tmp_path) == []
    items = await _plan(session, posts[:1], tmp_path, FakeCovers())
    assert (len(items), items[0].error, items[0].kind) == (1, None, "detalle")


async def test_no_pisa_una_portada_cambiada_a_mano(session, posts, tmp_path):
    post = posts[0]
    await _plan(session, [post], tmp_path, FakeCovers())
    await _edit(session, post, cover_image_url="https://cdn/a-mano.webp")
    assert "NO se toca" in (await cover_refresh.apply(session, Store(), tmp_path))[0]
    assert (await _row(session, post))["cover_image_url"] == "https://cdn/a-mano.webp"


async def test_sin_slug_solo_entran_los_que_no_tienen_portada_ilustrada(session, posts, tmp_path):
    await _edit(session, posts[0], cover_image_url="https://cdn/blog-images/autopublish/x/portada-persona-ab.webp")
    await _edit(session, posts[1], status="draft")
    items = await cover_refresh.plan(session, FakeCovers(), _download, tmp_path, limit=1)
    assert [item.slug for item in items] == [posts[2].slug]


async def test_el_publicador_sabe_que_portadas_hay_al_lado(session, posts):
    await _edit(session, posts[0], cover_image_url="https://cdn/blog-images/autopublish/x/portada-persona-ab.webp")
    recent = await DriveImportRepository(session).recent_covers()
    assert [(cover.kind, cover.alt) for cover in recent[:2]] == [("persona", "vieja 0"), (None, "vieja 1")]
