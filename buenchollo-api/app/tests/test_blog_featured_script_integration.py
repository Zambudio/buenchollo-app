"""`scripts/blog_featured.py`: deja marcados solo los tres artículos elegidos sin tocar
la fecha de edición. PostgreSQL real; todo va en una transacción que se deshace."""

import json
from datetime import datetime, timezone
from urllib.parse import urlsplit

import pytest
import pytest_asyncio
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.config import get_settings
from app.modules.blog.domain.models import BlogPost
from scripts import blog_featured as script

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

EDITED = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
MESH, SHREDDERS, SPEAKERS = script.KEEP


@pytest_asyncio.fixture
async def session():
    engine = create_async_engine(_DB_URL, connect_args={"statement_cache_size": 0})
    async with AsyncSession(engine, expire_on_commit=False) as session:
        await session.execute(delete(BlogPost))
        for slug, status, featured in [
            (MESH, "published", True),
            (SHREDDERS, "published", True),
            (SPEAKERS, "published", False),
            ("webcams", "published", True),
            ("programado", "scheduled", True),
            ("borrador", "draft", True),
            ("normal", "published", False),
        ]:
            session.add(BlogPost(title=slug, slug=slug, status=status, is_featured=featured, updated_at=EDITED))
        await session.flush()
        yield session
        await session.rollback()
    await engine.dispose()


async def _featured(session) -> set[str]:
    return set((await session.execute(select(BlogPost.slug).where(BlogPost.is_featured))).scalars())


async def _dates(session) -> set[datetime]:
    return set((await session.execute(select(BlogPost.updated_at))).scalars())


BEFORE = {MESH, SHREDDERS, "webcams", "programado", "borrador"}


async def test_plan_only_reads(session):
    changes = await script.plan(session)

    assert {(c.slug, c.to) for c in changes} == {
        (SPEAKERS, True), ("webcams", False), ("programado", False), ("borrador", False),
    }
    assert await _featured(session) == BEFORE


async def test_apply_leaves_only_the_three_and_keeps_the_edit_date(session, tmp_path):
    backup = tmp_path / "copia" / "destacados.json"

    await script.apply(session, backup)

    assert await _featured(session) == set(script.KEEP)
    assert await _dates(session) == {EDITED}
    assert {row["slug"] for row in json.loads(backup.read_text("utf-8"))} == {SPEAKERS, "webcams", "programado", "borrador"}
    assert await script.plan(session) == []


async def test_undo_restores_what_it_changed_and_keeps_the_edit_date(session, tmp_path):
    backup = tmp_path / "destacados.json"
    await script.apply(session, backup)

    await script.undo(session, backup)

    assert await _featured(session) == BEFORE
    assert await _dates(session) == {EDITED}


async def test_undo_respects_what_was_changed_by_hand_afterwards(session, tmp_path):
    backup = tmp_path / "destacados.json"
    await script.apply(session, backup)
    await session.execute(update(BlogPost).where(BlogPost.slug == "webcams").values(is_featured=True))

    undone = await script.undo(session, backup)

    assert "webcams" not in {c.slug for c in undone}
    assert await _featured(session) == BEFORE


async def test_a_backup_is_never_overwritten(session, tmp_path):
    backup = tmp_path / "destacados.json"
    backup.write_text("[]", "utf-8")

    with pytest.raises(FileExistsError):
        await script.apply(session, backup)

    assert await _featured(session) == BEFORE


async def test_if_one_of_the_three_is_missing_nothing_changes(session, tmp_path):
    await session.execute(delete(BlogPost).where(BlogPost.slug == MESH))

    with pytest.raises(SystemExit, match=MESH):
        await script.apply(session, tmp_path / "destacados.json")

    assert "webcams" in await _featured(session)
