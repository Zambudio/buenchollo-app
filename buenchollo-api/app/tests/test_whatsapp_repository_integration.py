"""WhatsAppRepository contra PostgreSQL real (transacción revertida)."""
import uuid
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.config import get_settings
from app.modules.whatsapp.domain.models import WhatsAppPost
from app.modules.whatsapp.infrastructure.repository import WhatsAppRepository

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


@pytest_asyncio.fixture
async def session():
    engine = create_async_engine(get_settings().database_url, connect_args={"statement_cache_size": 0})
    conn = await engine.connect()
    trans = await conn.begin()
    try:
        yield AsyncSession(bind=conn, expire_on_commit=False)
    finally:
        await trans.rollback()
        await conn.close()
        await engine.dispose()


async def test_cola_de_la_mas_reciente_a_la_mas_antigua_sin_caducadas(session):
    repo = WhatsAppRepository(session)
    now = datetime.now(timezone.utc)
    tag = uuid.uuid4().hex[:8]
    ages = {"caducada": timedelta(hours=13), "vieja": timedelta(hours=5), "nueva": timedelta(minutes=10)}
    for name, age in ages.items():
        await repo.add_post(WhatsAppPost(text=f"{tag}-{name}", created_at=now - age, not_before=now - age))
    await repo.add_post(WhatsAppPost(text=f"{tag}-espera", created_at=now, not_before=now + timedelta(minutes=2)))

    cutoff = now - timedelta(hours=12)
    first = await repo.next_due(now, cutoff)
    assert first.text == f"{tag}-nueva"

    first.status = "published"
    await session.flush()
    assert (await repo.next_due(now, cutoff)).text == f"{tag}-vieja"
    assert [p.text for p in await repo.stale_pending(cutoff) if p.text.startswith(tag)] == [f"{tag}-caducada"]
