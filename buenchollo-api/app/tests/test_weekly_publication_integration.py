"""El resumen semanal contra PostgreSQL real: una sola vez aunque haya carreras o caídas."""

import asyncio
import uuid
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core import events
from app.core.config import get_settings
from app.modules.deals.domain.week import MADRID
from app.modules.telegram.application import weekly_publication as wp
from app.modules.telegram.application.post_generator import TelegramPostGenerator
from app.modules.telegram.application.weekly_digest import WeeklyDigestService
from app.modules.telegram.domain.exceptions import TelegramPublicationConflict
from app.modules.telegram.domain.models import TelegramPublication, TelegramRelay
from app.modules.telegram.infrastructure.publication_repository import TelegramPublicationRepository
from app.modules.telegram.infrastructure.relay_repository import TelegramRelayRepository
from app.tests.test_main_channel import SETTINGS, Channel, FakeBot, FakeService, publisher
from app.tests.test_weekly_digest import NOW, FakeAmazon, FakeRepo, _deal

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


@pytest_asyncio.fixture
async def world(monkeypatch):
    engine = create_async_engine(get_settings().database_url, connect_args={"statement_cache_size": 0})
    channel_id = f"-100{uuid.uuid4().int % 10**10}"
    # La clave es la semana: cada prueba usa la suya, siempre a las 22:30 de Madrid (también en verano).
    now = (NOW.astimezone(MADRID) + timedelta(weeks=uuid.uuid4().int % 5000)).astimezone(timezone.utc)
    settings = SETTINGS.model_copy(update={"telegram_main_channel_id": channel_id, "whatsapp_enabled": False,
                                           "telegram_admin_channel_id": ""})

    class Week(FakeRepo):
        async def get_top_discount_active_since(self, since, limit, offset=0):
            return self.deals[offset : offset + limit]

    class World:
        seen: list = []

        def __init__(self):
            self.channel, self.now = Channel(), now
            self.service = FakeService(self.channel)

        @staticmethod
        def session():
            return AsyncSession(bind=engine, expire_on_commit=False)

        async def run(self, method="run_due", at=None):
            """Cada paso, como un proceso nuevo."""
            relays, bot = TelegramRelayRepository(self.session), FakeBot(self.channel)
            async with self.session() as session:
                digests = WeeklyDigestService(
                    Week([_deal(i) for i in range(10)]), FakeAmazon(),
                    TelegramPostGenerator(ai_service=object()).build_entities, bot.download_image, "https://bct.test",
                )
                weekly = wp.WeeklyPublisher(session, settings, digests, publisher(self.service, relays, settings), bot,
                                            relays, TelegramPublicationRepository(session))
                return await getattr(weekly, method)(at or now)

        async def rows(self, model=TelegramRelay):
            async with self.session() as s:
                return list(await s.scalars(select(model).where(model.channel_id == channel_id)))

        async def set(self, **values):
            async with self.session() as s:
                await s.execute(update(TelegramRelay).where(TelegramRelay.channel_id == channel_id).values(**values))
                await s.commit()

    world, seen = World(), []

    async def publish(event):
        seen.append(event)

    world.seen = seen
    monkeypatch.setattr(events, "publish", publish)
    yield world
    async with world.session() as s:
        for model in (TelegramRelay, TelegramPublication):
            await s.execute(delete(model).where(model.channel_id == channel_id))
        await s.commit()
    await engine.dispose()


async def test_a_la_vez_y_despues_sale_una_sola_vez(world):
    results = await asyncio.gather(*(world.run("publish") for _ in range(4)), return_exceptions=True)
    assert sum(isinstance(r, tuple) for r in results) == 1
    assert all(isinstance(r, (tuple, TelegramPublicationConflict)) for r in results)
    assert await world.run() is False
    assert world.channel.posts == ["mensajero"]
    [publication] = await world.rows(TelegramPublication)
    assert (publication.source, publication.telegram_message_id) == ("weekly", 77)
    assert world.seen == []


async def test_caida_a_mitad_de_envio_no_se_repite_y_se_sabe(world):
    """El proceso muere con el encargo abierto: nadie lo repite, y si salió se dice lo de WhatsApp."""
    def die(key, **post):
        world.channel.posts.append("mensajero")
        raise KeyboardInterrupt

    world.service.send = die
    with pytest.raises(BaseException):
        await world.run()
    assert [r.state for r in await world.rows()] == ["llamando"]
    assert await world.run() is False
    long_ago = datetime.now(timezone.utc) - timedelta(minutes=30)
    await world.set(state="enviado", created_at=long_ago, closed_at=long_ago)
    assert await world.run() is False and await world.run() is False
    assert world.channel.posts == ["mensajero"]
    assert ["WhatsApp" in e.text for e in world.seen] == [True]


async def test_caida_antes_de_enviar_sale_en_el_siguiente_paso(world):
    """Nada apuntado: ni duplicado posible ni semana perdida."""
    assert await world.rows() == []
    assert await world.run(at=world.now + timedelta(minutes=40)) is True
    await world.run("check_last", world.now + timedelta(hours=11))
    assert world.channel.posts == ["mensajero"] and world.seen == []


async def test_el_reintento_tras_un_rechazo_lleva_otra_clave(world):
    world.service.ready = False
    good = FakeBot._post

    def rejected(self, *args, **kwargs):
        self._reset_result()
        self.last_error = "Telegram error 400"
        return False

    FakeBot._post = rejected
    try:
        assert await world.run() is False
    finally:
        FakeBot._post = good
    assert await world.run() is True
    assert sorted(r.state for r in await world.rows()) == ["enviado", "fallido"]


async def test_una_duda_que_no_salio_se_reintenta_y_whatsapp_no_se_repite(world, monkeypatch):
    copies = []
    monkeypatch.setattr(wp, "send_whatsapp_copy", lambda bot, **kwargs: copies.append(kwargs))
    world.service.outcome = "dudoso"
    await world.run()
    assert [r.state for r in await world.rows()] == ["dudoso"]
    assert await world.run() is False
    await world.set(state="no_salio", closed_at=datetime.now(timezone.utc))
    world.service.outcome = "enviado"
    assert await world.run() is True and await world.run() is False
    assert sorted(r.state for r in await world.rows()) == ["enviado", "no_salio"]
    assert len(copies) == 1


async def test_el_aviso_de_un_envio_a_medias_lo_da_un_solo_proceso(world):
    await world.run()
    [relay] = await world.rows()
    relays = TelegramRelayRepository(world.session)
    assert sorted(await asyncio.gather(*(relays.claim_notice(relay.key) for _ in range(4)))) == [False] * 3 + [True]
