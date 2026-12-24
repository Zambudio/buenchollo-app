"""Una visita no es una edición: suma al contador y no toca `updated_at`, la fecha
que sale como «Actualizado el» y en el sitemap. PostgreSQL real, porque la pone el
`onupdate=func.now()` del modelo. Hace COMMIT: solo contra una BD desechable."""

import uuid
from datetime import datetime, timezone
from urllib.parse import urlsplit

import pytest
import pytest_asyncio
from sqlalchemy import delete, event
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

import app.modules.users.domain.models  # noqa: F401
from app.core.config import get_settings
from app.modules.analytics.application.service import PageViewEvent
from app.modules.analytics.domain.models import AnalyticsBlogDailyView, AnalyticsEvent
from app.modules.analytics.infrastructure.repository import AnalyticsRepository
from app.modules.blog.domain.models import BlogPost
from app.modules.blog.infrastructure.repository import BlogPostRepository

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


@pytest_asyncio.fixture
async def session():
    engine = create_async_engine(_DB_URL, connect_args={"statement_cache_size": 0})
    async with AsyncSession(engine, expire_on_commit=False) as session:
        yield session
    await engine.dispose()


@pytest_asyncio.fixture
async def post(session):
    slug = f"it-visitas-{uuid.uuid4().hex[:8]}"
    entity = BlogPost(title=slug, slug=slug, status="published", published_at=EDITED, updated_at=EDITED)
    session.add(entity)
    await session.commit()
    post_id = entity.id
    yield entity
    await session.rollback()
    for model in (AnalyticsEvent, AnalyticsBlogDailyView):
        await session.execute(delete(model).where(model.blog_post_id == post_id))
    await session.execute(delete(BlogPost).where(BlogPost.id == post_id))
    await session.commit()


async def _visit(session, post, visitor: str) -> int | None:
    views = await AnalyticsRepository(session).record_page_view(
        PageViewEvent(
            visitor_hash=visitor * 64,
            session_hash=visitor * 64,
            path=f"/blog/{post.slug}",
            source="direct",
            source_detail="direct",
            medium="none",
            campaign=None,
            referrer_host=None,
        )
    )
    await session.commit()
    await session.refresh(post)
    return views


async def test_visits_add_to_the_counter_and_keep_the_edit_date(session, post):
    assert await _visit(session, post, "a") == 1
    assert await _visit(session, post, "a") == 1, "la misma persona cuenta una vez al día"
    assert await _visit(session, post, "b") == 2

    assert post.view_count == 2
    assert post.updated_at == EDITED


async def test_a_visit_does_not_download_the_article(session, post):
    statements = []
    engine = session.get_bind()
    event.listen(engine, "before_cursor_execute", lambda _c, _cur, sql, *_: statements.append(sql))
    await AnalyticsRepository(session).record_page_view(
        PageViewEvent(
            visitor_hash="c" * 64, session_hash="c" * 64, path=f"/blog/{post.slug}", source="direct",
            source_detail="direct", medium="none", campaign=None, referrer_host=None,
        )
    )
    await session.commit()

    assert any("blog_posts" in sql for sql in statements)
    assert not any("blog_posts.content" in sql for sql in statements)


async def test_a_real_edit_changes_the_date(session, post):
    await _visit(session, post, "a")

    post.title = "Título corregido"
    await BlogPostRepository(session).update(post)
    await session.commit()
    await session.refresh(post)

    assert post.updated_at > EDITED
    assert post.view_count == 1
