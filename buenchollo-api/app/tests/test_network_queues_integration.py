"""Colas de Instagram y Facebook contra PostgreSQL real: repetidos y chollos caducados."""
import uuid
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.config import Settings, get_settings
from app.modules.deals.domain.models import Deal
from app.modules.facebook.application.queue import queue_facebook_post
from app.modules.facebook.infrastructure.repository import FacebookRepository
from app.modules.instagram.application.queue import queue_instagram_post
from app.modules.instagram.infrastructure.repository import InstagramRepository

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

SETTINGS = Settings(telegram_enabled=True, facebook_enabled=True, instagram_enabled=True)
NETWORKS = [(queue_instagram_post, InstagramRepository), (queue_facebook_post, FacebookRepository)]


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


async def _deal(session, **kw) -> str:
    deal = Deal(title="Chollo", slug=f"red-{uuid.uuid4().hex[:8]}", current_price=10, affiliate_url="https://a",
                images=[], temperature=0, votes_up=0, votes_down=0, click_count=0, comment_count=0,
                favorite_count=0, **kw)
    session.add(deal)
    await session.flush()
    return deal.id


@pytest.mark.parametrize("queue, repository", NETWORKS)
async def test_el_mismo_chollo_no_se_repite_en_24_horas(session, queue, repository):
    now = datetime.now(timezone.utc)
    deal, other = await _deal(session), await _deal(session)

    async def add(deal_id, hours=0, text="🍄 Webcam"):
        return await queue(session, SETTINGS, deal_id=deal_id, telegram_text=text, card=b"C", image_url=None,
                           now=now + timedelta(hours=hours))

    assert await add(deal)  # al canal Admin, para revisarlo
    assert not await add(deal, text="🍄 Webcam corregida")  # y después al principal
    assert await add(other)
    assert not await add(deal, hours=23)
    assert await add(deal, hours=25)

    unsaved = f"🍄 Sin guardar {uuid.uuid4().hex}"
    assert await add(None, text=unsaved)
    assert not await add(None, text=unsaved)
    assert await add(None, text=f"{unsaved} otro")


@pytest.mark.parametrize("queue, repository", NETWORKS)
async def test_lo_que_no_llego_a_salir_se_puede_volver_a_publicar(session, queue, repository):
    deal = await _deal(session)
    kw = dict(deal_id=deal, telegram_text="🍄 Webcam", card=b"C", image_url=None)
    assert await queue(session, SETTINGS, **kw)
    [post] = [p for p in await repository(session).recent(50) if p.deal_id == deal]
    post.status = "error"
    await session.flush()
    assert await queue(session, SETTINGS, **kw)


@pytest.mark.parametrize("queue, repository", NETWORKS)
async def test_chollo_caducado_por_estado_o_por_fecha(session, queue, repository):
    now = datetime.now(timezone.utc)
    repo = repository(session)
    assert await repo.deal_expired(await _deal(session, status="expired"), now)
    assert await repo.deal_expired(await _deal(session, status="active", expires_at=now - timedelta(minutes=1)), now)
    # Las que solo van a Telegram dejan la ficha en borrador: siguen valiendo.
    for kw in ({"status": "active"}, {"status": "draft"}, {"status": "active", "expires_at": now + timedelta(minutes=1)}):
        assert not await repo.deal_expired(await _deal(session, **kw), now)
    assert not await repo.deal_expired(None, now)


@pytest.mark.parametrize("queue, repository", NETWORKS)
async def test_si_el_dueno_lo_repite_a_proposito_vuelve_a_salir(session, queue, repository):
    deal = await _deal(session)
    for deal_id in (deal, None):
        kw = dict(telegram_text=f"🍄 Webcam {uuid.uuid4().hex}", card=b"C", image_url=None)
        assert await queue(session, SETTINGS, deal_id=deal_id, **kw)
        assert not await queue(session, SETTINGS, deal_id=deal_id, **kw)
        assert await queue(session, SETTINGS, deal_id=deal_id, repeat=True, **kw)
