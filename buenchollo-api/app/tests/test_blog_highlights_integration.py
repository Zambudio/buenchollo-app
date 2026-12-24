"""Carrusel de la portada del blog: qué artículos salen y que la lista de debajo no
los repita ni pierda ninguno. PostgreSQL real, porque la selección es SQL. Todo va en
una transacción que se deshace: no deja datos."""

from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import delete, event
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.config import get_settings
from app.core.database import get_db
from app.core.rate_limit import limiter
from app.main import app
from app.modules.blog.domain.highlights import MIN_LIKES, MIN_VIEWS
from app.modules.blog.domain.models import BlogCategory, BlogPost
from app.modules.blog.infrastructure.repository import BlogPostRepository

_DB_URL = get_settings().database_url or ""

pytestmark = [
    pytest.mark.integration,
    pytest.mark.asyncio,
    pytest.mark.skipif(not _DB_URL, reason="DATABASE_URL no configurada: test de integración con PostgreSQL"),
    pytest.mark.skipif(
        "supabase" in (urlsplit(_DB_URL).hostname or ""),
        reason="Vacía el blog dentro de la transacción: solo contra una BD desechable, nunca contra Supabase",
    ),
]

NOW = datetime.now(timezone.utc)


@pytest_asyncio.fixture
async def session():
    engine = create_async_engine(_DB_URL, connect_args={"statement_cache_size": 0})
    async with AsyncSession(engine, expire_on_commit=False) as session:
        await session.execute(delete(BlogPost))
        yield session
        await session.rollback()
    await engine.dispose()


@pytest_asyncio.fixture
async def get(session, monkeypatch):
    monkeypatch.setattr(limiter, "enabled", False)
    app.dependency_overrides[get_db] = lambda: session
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:

        async def _get(**params) -> dict:
            response = await client.get("/v1/blog/posts", params={"page_size": 5, "highlights": True, **params})
            assert response.status_code == 200, response.text
            return response.json()

        yield _get
    app.dependency_overrides.pop(get_db)


async def _posts(session, count: int, **by_age) -> None:
    """`p01` es el más reciente. `by_age`: campos extra de un artículo, p. ej. `p03={"votes_up": 9}`."""
    for n in range(1, count + 1):
        slug = f"p{n:02}"
        fields = {"status": "published", "published_at": NOW - timedelta(days=n), **by_age.get(slug, {})}
        session.add(BlogPost(title=f"Artículo {slug}", slug=slug, **fields))
    await session.flush()


def _slugs(items: list[dict]) -> list[str]:
    return [item["slug"] for item in items]


FEATURED = {"is_featured": True}


async def test_featured_by_hand_go_first_and_the_oldest_complete_the_four(session, get):
    await _posts(session, 14, p02=FEATURED, p09=FEATURED)

    page = await get()

    assert _slugs(page["highlights"]) == ["p02", "p09", "p14", "p13"]
    assert _slugs(page["items"]) == ["p01", "p03", "p04", "p05", "p06"]


async def test_with_more_than_four_by_hand_the_rest_stay_in_the_list(session, get):
    await _posts(session, 8, **{f"p{n:02}": FEATURED for n in range(1, 7)})

    page = await get()

    assert _slugs(page["highlights"]) == ["p01", "p02", "p03", "p04"]
    assert _slugs(page["items"]) == ["p05", "p06", "p07", "p08"]


async def test_articles_with_enough_data_complete_by_likes_and_then_views(session, get):
    await _posts(
        session, 14,
        p01={"votes_up": MIN_LIKES * 10},  # de la primera página: no completa
        p07={"view_count": MIN_VIEWS},
        p08={"votes_up": MIN_LIKES},
        p09={"view_count": MIN_VIEWS + 1},
        p10={"votes_up": MIN_LIKES - 1, "view_count": MIN_VIEWS - 1},  # le falta: como sin datos
    )

    assert _slugs((await get())["highlights"]) == ["p08", "p09", "p07", "p14"]


async def test_without_enough_data_the_selection_does_not_move_with_each_visit(session, get):
    await _posts(session, 12)
    before = _slugs((await get())["highlights"])

    post = (await session.execute(BlogPost.__table__.select().where(BlogPost.slug == "p08"))).one()
    await session.execute(
        BlogPost.__table__.update().where(BlogPost.id == post.id).values(view_count=MIN_VIEWS - 1, votes_up=1)
    )

    assert before == ["p12", "p11", "p10", "p09"]
    assert _slugs((await get())["highlights"]) == before


async def test_paging_shows_every_article_once(session, get):
    await _posts(session, 19, p03=FEATURED, p08=FEATURED, p12={"view_count": MIN_VIEWS})

    pages = [await get(page=n) for n in (1, 2, 3)]

    assert [p["total"] for p in pages] == [15] * 3
    assert [p["total_pages"] for p in pages] == [3] * 3
    assert [p["highlights"] for p in pages[1:]] == [[], []], "el carrusel es de la primera página"
    seen = _slugs(pages[0]["highlights"]) + [slug for p in pages for slug in _slugs(p["items"])]
    assert sorted(seen) == [f"p{n:02}" for n in range(1, 20)]


async def test_only_published_articles_are_chosen(session, get):
    draft = {"status": "draft", "published_at": None, "is_featured": True}
    scheduled = {"status": "scheduled", "published_at": None, "is_featured": True}
    future = {"published_at": NOW + timedelta(days=1), "is_featured": True}
    await _posts(session, 4, p01=draft, p02=scheduled, p03=future)

    page = await get()

    assert page["highlights"] == []
    assert _slugs(page["items"]) == ["p04"]


async def test_few_articles_and_none_by_hand_leave_no_carousel(session, get):
    await _posts(session, 5)

    page = await get()

    assert page["highlights"] == []
    assert len(page["items"]) == page["total"] == 5


@pytest.mark.parametrize("filters", [{"search": "Artículo"}, {"category": "it-carrusel"}, {"featured": True}])
async def test_with_filters_there_is_no_carousel_and_the_list_is_complete(session, get, filters):
    category = BlogCategory(name="Carrusel", slug="it-carrusel")
    session.add(category)
    await session.flush()
    fields = {"is_featured": True, "category_id": category.id}
    await _posts(session, 3, p01=fields, p02=fields, p03=fields)

    page = await get(**filters)

    assert page["highlights"] == []
    assert _slugs(page["items"]) == ["p01", "p02", "p03"]


async def test_a_web_that_does_not_ask_for_the_carousel_gets_the_complete_list(session, get):
    """La web publicada antes que esta API, el RSS y la portada piden la lista sin `highlights`."""
    await _posts(session, 4, p02=FEATURED)

    page = await get(highlights=False)

    assert page["highlights"] == []
    assert _slugs(page["items"]) == ["p01", "p02", "p03", "p04"]


async def test_the_sitemap_only_reads_the_slug_and_the_dates(session):
    await _posts(session, 2)
    seen = []
    connection = await session.connection()
    event.listen(connection.sync_connection, "before_cursor_execute", lambda *args: seen.append(args[2]))

    entries = await BlogPostRepository(session).get_sitemap_entries()

    assert [entry.slug for entry in entries] == ["p01", "p02"]
    assert entries[0].published_at == NOW - timedelta(days=1) and entries[0].updated_at
    assert len(seen) == 1 and "content" not in seen[0]
