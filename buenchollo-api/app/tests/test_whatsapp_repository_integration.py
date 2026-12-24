"""WhatsAppRepository contra PostgreSQL real."""
import asyncio
import uuid
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.config import get_settings
from app.modules.deals.domain.models import Deal
from app.modules.whatsapp.domain.models import WhatsAppPost
from app.modules.whatsapp.infrastructure.repository import WhatsAppRepository

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

REASON = "Caducada"


def _deal(tag: str, **kw) -> Deal:
    return Deal(title=tag, slug=f"wa-{tag}-{uuid.uuid4().hex[:8]}", current_price=10, affiliate_url="https://a",
                images=[], temperature=0, votes_up=0, votes_down=0, click_count=0, comment_count=0,
                favorite_count=0, **kw)


@pytest_asyncio.fixture
async def engine():
    engine = create_async_engine(get_settings().database_url, connect_args={"statement_cache_size": 0})
    yield engine
    await engine.dispose()


@pytest_asyncio.fixture
async def session(engine):
    conn = await engine.connect()
    trans = await conn.begin()
    try:
        yield AsyncSession(bind=conn, expire_on_commit=False)
    finally:
        await trans.rollback()
        await conn.close()


async def test_cola_de_la_mas_reciente_a_la_mas_antigua_sin_chollos_caducados(session):
    repo = WhatsAppRepository(session)
    now = datetime.now(timezone.utc)
    tag = uuid.uuid4().hex[:8]
    live, expired, past_date = _deal("vivo"), _deal("caducado", status="expired"), _deal(
        "fecha", expires_at=now - timedelta(minutes=1)
    )
    session.add_all([live, expired, past_date])
    await session.flush()

    def post(name, age, deal=None, wait=timedelta(0)):
        return WhatsAppPost(text=f"{tag}-{name}", deal_id=deal.id if deal else None,
                            created_at=now - age, not_before=now - age + wait)

    for p in [
        post("vieja", timedelta(hours=30), live),
        post("media", timedelta(hours=2)),
        post("caducado", timedelta(minutes=5), expired),
        post("fecha", timedelta(minutes=5), past_date),
        post("nueva", timedelta(minutes=10), live),
        post("espera", timedelta(0), live, wait=timedelta(minutes=2)),
    ]:
        await repo.add_post(p)

    order = []
    while (due := await repo.next_due(now)) is not None:
        order.append(due.text.removeprefix(f"{tag}-"))
        due.status = "published"
        await session.flush()
    assert order == ["nueva", "media", "vieja"]

    discarded = await repo.discard_expired(now, REASON)
    assert sorted(t.removeprefix(f"{tag}-") for _, t in discarded if t.startswith(tag)) == ["caducado", "fecha"]
    assert await repo.discard_expired(now, REASON) == []


async def test_dos_ejecuciones_a_la_vez_descartan_cada_caducada_una_sola_vez(engine):
    now = datetime.now(timezone.utc)
    async with AsyncSession(engine, expire_on_commit=False) as setup:
        deal = _deal("caducado", status="expired")
        setup.add(deal)
        await setup.flush()
        post = WhatsAppPost(text=f"wa-{uuid.uuid4().hex[:8]}", deal_id=deal.id, created_at=now, not_before=now)
        setup.add(post)
        await setup.commit()
    try:
        async with AsyncSession(engine) as first, AsyncSession(engine) as second:
            claimed = await WhatsAppRepository(first).discard_expired(now, REASON)  # bloquea la fila, sin commit
            competing = asyncio.create_task(WhatsAppRepository(second).discard_expired(now, REASON))
            await asyncio.sleep(0.5)
            assert not competing.done()  # espera al bloqueo en vez de saltarse la fila
            await first.commit()
            assert [post_id for post_id, _ in claimed] == [post.id]
            assert await competing == []
            await second.commit()
    finally:
        async with AsyncSession(engine) as cleanup:
            await cleanup.execute(delete(WhatsAppPost).where(WhatsAppPost.id == post.id))
            await cleanup.execute(delete(Deal).where(Deal.id == deal.id))
            await cleanup.commit()


async def test_se_descarta_lo_de_mas_de_24_horas_salvo_lo_que_se_estaba_enviando(session):
    repo = WhatsAppRepository(session)
    now = datetime.now(timezone.utc)
    limit = now - timedelta(hours=24)
    old, recent, halfway = (
        WhatsAppPost(text=uuid.uuid4().hex, created_at=at, sending_at=sending)
        for at, sending in ((limit - timedelta(minutes=1), None), (limit, None), (limit - timedelta(hours=1), now))
    )
    for post in (old, recent, halfway):
        await repo.add_post(post)

    assert old.id in (discarded := await repo.discard_older(limit, REASON))
    assert recent.id not in discarded and halfway.id not in discarded
    await session.refresh(old)
    assert (old.status, old.last_error) == ("error", REASON)
    assert await repo.discard_older(limit, REASON) == []


async def test_lo_descartado_se_ve_aunque_haya_muchas_mas_recientes(session):
    """`/whatsapp/status` lo enseña aparte, con el fallo que ya tuviera."""
    repo = WhatsAppRepository(session)
    now = datetime.now(timezone.utc)
    old = WhatsAppPost(text="VIEJA", created_at=now - timedelta(hours=25), last_error="Subida fallida")
    for post in (old, *(WhatsAppPost(text=uuid.uuid4().hex, created_at=now) for _ in range(11))):
        await repo.add_post(post)
    await repo.discard_older(now - timedelta(hours=24), REASON)

    assert old.id not in [post.id for post in await repo.recent()]
    await session.refresh(old)
    assert old.id in [post.id for post in await repo.recent(status="error")]
    assert old.last_error == f"{REASON}: Subida fallida"
