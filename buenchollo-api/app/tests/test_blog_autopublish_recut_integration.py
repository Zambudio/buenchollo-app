"""Plan, aplicación y vuelta atrás de los recortes contra PostgreSQL real.
Hace COMMIT: solo contra una BD desechable (CI), nunca contra Supabase."""

import io
import uuid
from datetime import datetime, timezone
from urllib.parse import urlsplit

import pytest
import pytest_asyncio
from PIL import Image, ImageDraw
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

import app.modules.users.domain.models  # noqa: F401
from app.core.config import get_settings
from app.modules.blog.domain.models import BlogPost
from app.modules.blog_autopublish.application import recut
from app.modules.blog_autopublish.domain.editor_doc import image, product_card
from app.modules.blog_autopublish.domain.ports import CutoutUnavailableError, ProductFacts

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

EDITED = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
LOST, GOOD, GONE = "B000000001", "B000000002", "B000000003"


def _png(picture: Image.Image) -> bytes:
    out = io.BytesIO()
    picture.save(out, "PNG")
    return out.getvalue()


def _photo(asin: str) -> bytes:
    picture = Image.new("RGB", (300, 300), "white")
    draw = ImageDraw.Draw(picture)
    draw.rectangle((60, 60, 120, 240), fill=(40, 40, 40))
    if asin == LOST:
        draw.rectangle((121, 60, 240, 240), fill=(120, 60, 60))
    return _png(picture)


class Catalog:
    def facts(self, asins):
        return [ProductFacts(a, a, "", (), a, True) for a in asins if a != GONE]

    def download_image(self, url):
        return _photo(url)


class Remover:
    """Solo ve la tira oscura: en LOST falta el resto."""

    def mask(self, photo, model):
        mask = Image.new("L", (300, 300), 0)
        ImageDraw.Draw(mask).rectangle((60, 60, 120, 240), fill=255)
        return _png(mask)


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
async def post(session):
    slug = f"it-recut-{uuid.uuid4().hex[:8]}"
    urls = {asin: f"https://cdn/blog-images/autopublish/{slug}/{asin}.webp" for asin in (LOST, GOOD, GONE)}
    content = {"type": "doc", "content": [
        node
        for asin, url in urls.items()
        for node in (image(url, asin), product_card(asin, f"https://www.amazon.es/dp/{asin}?tag=t-21", url))
    ]}
    entity = BlogPost(title=slug, slug=slug, content=content, status="published", published_at=EDITED, updated_at=EDITED)
    session.add(entity)
    await session.commit()
    post_id = entity.id
    yield entity
    await session.execute(delete(BlogPost).where(BlogPost.id == post_id))
    await session.commit()


async def _content(session, post):
    await session.refresh(post)
    return post.content


async def test_simular_aplicar_y_deshacer(session, post, tmp_path):
    original, directory, store = post.content, tmp_path / "plan", Store()

    items = await recut.plan(session, Catalog(), Remover(), lambda url: b"publicada", directory, slugs=[post.slug])
    assert [(i.asin, bool(i.folder)) for i in items] == [(LOST, True), (GOOD, False), (GONE, False)]
    assert "a mano" in items[2].method
    folder = directory / items[0].folder
    assert (folder / "actual.webp").read_bytes() == b"publicada"
    assert (folder / "original").read_bytes() == _photo(LOST)
    assert await _content(session, post) == original, "simular no escribe"
    assert await recut.apply(session, store, directory, skip=[LOST]) == []
    await recut.apply(session, store, directory)
    changed = await _content(session, post)
    new_url = recut.read_plan(directory)[0].new_url
    assert recut.swap_urls(original, {items[0].old_url: new_url})[0] == changed != original
    with pytest.raises(FileExistsError, match="ya se ha aplicado"):
        await recut.plan(session, Catalog(), Remover(), lambda url: b"", directory)
    assert post.updated_at == EDITED, "la fecha de actualización del artículo no cambia"
    assert len(list((directory / "copias").iterdir())) == 1

    report = await recut.apply(session, store, directory)
    assert "nada que cambiar" in report[0] and len(store.uploads) == 1, "repetir no vuelve a subir"

    # Lo que se edite entre medias se conserva al deshacer.
    edited = {**changed, "content": [*changed["content"], {"type": "paragraph"}]}
    post.content = edited
    await session.commit()
    await recut.undo(session, directory)
    assert await _content(session, post) == {**original, "content": [*original["content"], {"type": "paragraph"}]}


async def test_una_simulacion_cortada_sigue_por_donde_iba(session, post, tmp_path):
    directory, slug = tmp_path / "plan", post.slug

    class Dies(Remover):
        left = 3  # las tres pasadas de la primera foto; en la segunda se cae

        def mask(self, photo, model):
            if not self.left:
                raise CutoutUnavailableError("caído")
            self.left -= 1
            return super().mask(photo, model)

    with pytest.raises(CutoutUnavailableError):
        await recut.plan(session, Catalog(), Dies(), lambda url: b"publicada", directory, slugs=[slug])
    assert [i.asin for i in recut.read_plan(directory)] == [LOST], "lo hecho queda guardado"

    downloads = []
    items = await recut.plan(session, Catalog(), Remover(), downloads.append, directory, slugs=[slug])
    assert [(i.asin, bool(i.folder)) for i in items] == [(LOST, True), (GOOD, False), (GONE, False)]
    assert downloads == [], "la primera no se repite"
