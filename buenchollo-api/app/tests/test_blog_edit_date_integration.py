"""`updated_at` es la fecha de la última edición de un artículo publicado. Publicar,
archivar o volver a publicar no son ediciones. PostgreSQL real, porque la fecha la
pone el `onupdate=func.now()` del modelo. Hace COMMIT: solo contra una BD desechable."""

import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

import pytest
import pytest_asyncio
from sqlalchemy import delete, update
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

import app.modules.users.domain.models  # noqa: F401
from app.core.config import get_settings
from app.modules.blog.application.blog_service import BlogPostService
from app.modules.blog.application.scheduler import _publish_due_posts
from app.modules.blog.domain.models import BlogPost
from app.modules.blog.infrastructure.repository import BlogCategoryRepository, BlogPostRepository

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

CREATED = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)


@pytest_asyncio.fixture
async def session():
    engine = create_async_engine(_DB_URL, connect_args={"statement_cache_size": 0})
    async with AsyncSession(engine, expire_on_commit=False) as session:
        yield session
    await engine.dispose()


@pytest_asyncio.fixture
async def post(session):
    slug = f"it-fecha-{uuid.uuid4().hex[:8]}"
    entity = BlogPost(title=slug, slug=slug, status="draft", created_at=CREATED, updated_at=CREATED)
    session.add(entity)
    await session.commit()
    post_id = entity.id
    yield entity
    await session.rollback()
    await session.execute(delete(BlogPost).where(BlogPost.id == post_id))
    await session.commit()


@pytest.fixture
def service(session, monkeypatch):
    async def publishable(self, post):
        return []

    monkeypatch.setattr(BlogPostService, "_publishability_errors", publishable)
    return BlogPostService(BlogPostRepository(session), BlogCategoryRepository(session))


async def _saved(session, post) -> BlogPost:
    await session.commit()
    await session.refresh(post)
    return post


async def _publish_when_due(session, post) -> None:
    """Adelanta la hora de la programación y ejecuta el job, como a su hora."""
    await session.execute(
        update(BlogPost)
        .where(BlogPost.id == post.id)
        .values(scheduled_for=datetime.now(timezone.utc) - timedelta(minutes=1), updated_at=BlogPost.updated_at)
    )
    await session.commit()
    assert await _publish_due_posts(BlogPostRepository(session)) == 1


async def test_publishing_by_hand_is_not_an_edit(session, service, post):
    await service.publish_post(post.id)

    saved = await _saved(session, post)
    assert saved.published_at > CREATED
    assert saved.updated_at == saved.published_at


async def test_publishing_a_scheduled_post_is_not_an_edit(session, service, post):
    await service.schedule_post(post.id, datetime.now(timezone.utc) + timedelta(hours=1))
    await _publish_when_due(session, post)

    saved = await _saved(session, post)
    assert saved.status == "published"
    assert saved.updated_at == saved.published_at


async def test_editing_after_publishing_changes_the_date(session, service, post):
    await service.publish_post(post.id)
    await session.commit()

    await service.update_post(post.id, {"title": "Título corregido"})

    saved = await _saved(session, post)
    assert saved.updated_at > saved.published_at


async def test_saving_without_changes_is_not_an_edit(session, service, post):
    await service.publish_post(post.id)
    await session.commit()

    await service.update_post(post.id, {"title": post.title, "content": dict(post.content), "tags": list(post.tags)})

    saved = await _saved(session, post)
    assert saved.updated_at == saved.published_at


@pytest.mark.parametrize("edited", [False, True])
@pytest.mark.parametrize("scheduled", [False, True])
async def test_archiving_and_publishing_again_keeps_the_edit_date(session, service, post, edited, scheduled):
    await service.publish_post(post.id)
    await session.commit()
    if edited:
        await service.update_post(post.id, {"title": "Título corregido"})
    before = await _saved(session, post)
    published_at, updated_at = before.published_at, before.updated_at

    await service.archive_post(post.id)
    await session.commit()
    if scheduled:
        await service.schedule_post(post.id, datetime.now(timezone.utc) + timedelta(hours=1))
        await session.commit()
        await _publish_when_due(session, post)
    else:
        await service.publish_post(post.id)

    saved = await _saved(session, post)
    assert saved.status == "published"
    assert (saved.published_at, saved.updated_at) == (published_at, updated_at)


@pytest.mark.parametrize("with_edit", [False, True])
async def test_only_the_featured_box_is_not_an_edit(session, service, post, with_edit):
    await service.publish_post(post.id)
    await session.commit()

    await service.update_post(
        post.id, {"title": "Título corregido" if with_edit else post.title, "tags": [], "is_featured": True}
    )

    saved = await _saved(session, post)
    assert saved.is_featured is True
    assert (saved.updated_at > saved.published_at) is with_edit
