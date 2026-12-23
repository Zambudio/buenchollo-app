"""Envíos dudosos contra PostgreSQL real: ninguno se queda sin resolver ni sin avisar."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
import pytest_asyncio
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.config import Settings, get_settings
from app.modules.telegram.application.doubts import DoubtResolver, record_doubt
from app.modules.telegram.domain.models import RELAY_OPEN, TelegramRelay
from app.modules.telegram.infrastructure.doubt_repository import TelegramDoubtRepository
from app.modules.telegram.infrastructure.relay_client import RelayAnswer
from app.modules.telegram.infrastructure.relay_repository import TelegramRelayRepository

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

MAIN, ADMIN, OWNER = "-1001", "-1002", 555
SETTINGS = Settings(
    telegram_enabled=True, telegram_bot_token="tok", telegram_main_channel_id=MAIN, telegram_admin_channel_id=ADMIN,
    telegram_ops_chat_id="",
)


class Service:
    def __init__(self):
        self.answers, self.owner, self.asked = {}, OWNER, []

    def status(self, key):
        self.asked.append(key)
        return self.answers.get(key)

    def health(self):
        return self.owner and SimpleNamespace(owner_id=self.owner)


class Bot:
    def __init__(self):
        self.sent, self.refuses = [], set()

    def send_admin_notification(self, text, chat_id=None):
        if chat_id in self.refuses:
            return False
        self.sent.append((chat_id, text))
        return True


@pytest_asyncio.fixture
async def world():
    engine = create_async_engine(get_settings().database_url, connect_args={"statement_cache_size": 0})
    session = AsyncSession(bind=engine, expire_on_commit=False)

    async def clean():
        await session.rollback()
        await session.execute(delete(TelegramRelay))
        await session.commit()

    class World:
        def __init__(self):
            self.session, self.service, self.bot = session, Service(), Bot()
            self.relays = TelegramRelayRepository(lambda: AsyncSession(bind=engine, expire_on_commit=False))

        async def relay(self, key, state="dudoso", title=None, content=None, source="auto"):
            when = None if state in RELAY_OPEN else func.now()
            session.add(TelegramRelay(
                key=key, channel_id=MAIN, content=content or key, state=state, title=title or key, source=source, closed_at=when,
            ))
            await session.commit()

        async def later(self, minutes):
            await session.execute(update(TelegramRelay).values(
                created_at=TelegramRelay.created_at - timedelta(minutes=minutes)))
            await session.commit()

        async def check(self):
            await DoubtResolver(session, SETTINGS, self.service, self.bot).run()

        async def states(self):
            return dict((await session.execute(select(TelegramRelay.key, TelegramRelay.state))).tuples().all())

    await clean()
    yield World()
    await clean()
    await session.close()
    await engine.dispose()


async def test_si_el_mensajero_lo_encuentra_no_hay_aviso(world):
    await world.relay("s-1")
    world.service.answers["s-1"] = RelayAnswer("enviado", "b", 77)
    await world.check()
    assert await world.states() == {"s-1": "enviado"} and world.bot.sent == []
    [relay] = await world.session.scalars(select(TelegramRelay).execution_options(populate_existing=True))
    assert relay.message_id == 77 and relay.closed_at >= relay.created_at
    assert await TelegramDoubtRepository(world.session).to_review() == []


async def test_si_no_salio_se_marca_y_se_avisa_una_vez(world):
    await world.relay("s-1", content="texto:x", title="Chollo")
    world.service.answers["s-1"] = RelayAnswer("rechazado", "b", reason="reinicio")
    await world.check()
    await world.check()
    assert await world.states() == {"s-1": "no_salio"}
    [(chat, text)] = world.bot.sent
    assert chat == str(OWNER) and "No han salido:\n• Chollo" in text
    # Ya se puede volver a publicar sin que el control de repetidos lo impida.
    assert await world.relays.open(
        "p-9", channel_id=MAIN, content="texto:x", title="Chollo", source="panel", state="llamando") == "p-9"


@pytest.mark.parametrize("answer", [None, RelayAnswer("dudoso", "b"), RelayAnswer("anulado", "b")])
async def test_al_acabar_el_plazo_hay_un_estado_final_y_un_aviso(world, answer):
    await world.relay("s-1")
    await world.relay("s-2")
    world.service.answers = {"s-1": answer, "s-2": answer}
    await world.later(9)
    await world.check()
    assert set((await world.states()).values()) == {"dudoso"} and world.bot.sent == []
    await world.later(2)
    await world.check()
    await world.check()
    assert set((await world.states()).values()) == {"sin_confirmar"}
    [(_, text)] = world.bot.sent
    assert "• s-1" in text and "• s-2" in text


async def test_lo_final_no_se_vuelve_a_preguntar(world):
    for state in ("enviado", "fallido", "sin_confirmar", "no_salio"):
        await world.relay(state, state)
    await world.relay("bot", "bot_enviando")
    await world.relay("en curso", "llamando")
    await world.check()
    assert world.service.asked == [] and len(world.bot.sent) == 1


async def test_un_proceso_que_cayo_se_pregunta_antes_de_darlo_por_perdido(world):
    for key in ("p-1", "p-2"):
        await world.relay(key, "llamando")
    await world.relay("p-3", "bot_enviando")
    await world.later(11)
    world.service.answers["p-1"] = RelayAnswer("enviado", "b", 5)
    await world.check()
    assert await world.states() == {"p-1": "enviado", "p-2": "sin_confirmar", "p-3": "sin_confirmar"}
    assert world.service.asked == ["p-1", "p-2"] and len(world.bot.sent) == 1


async def test_nunca_se_queda_en_silencio(world):
    """Sin chat privado, o si no lo admite, va al grupo de administración."""
    world.bot.refuses = {str(OWNER), ADMIN}
    await world.relay("uno", "sin_confirmar")
    await world.check()
    assert world.bot.sent == []
    world.bot.refuses = {str(OWNER)}
    await world.check()
    world.service.owner = None
    await world.relay("dos", "sin_confirmar")
    await world.check()
    assert [chat for chat, _ in world.bot.sent] == [ADMIN, ADMIN]


async def test_lo_que_envia_el_bot_sin_encargo_se_apunta_una_vez(world):
    doubt = {"key": "s-1", "channel_id": ADMIN, "content": "x", "title": "Chollo", "source": "auto"}
    for _ in range(2):
        await record_doubt(world.session, world.bot, ADMIN, **doubt)
    repo = TelegramDoubtRepository(world.session)
    [item] = await repo.to_review()
    assert item.title == "Chollo" and await repo.mark_reviewed("s-1", datetime.now(timezone.utc))
    assert not await repo.mark_reviewed("otra", datetime.now(timezone.utc))
    await world.session.commit()
    await world.check()
    assert await repo.to_review() == [] and world.bot.sent == []


async def test_si_no_se_puede_apuntar_avisa_en_el_momento(world):
    await record_doubt(
        world.session, world.bot, ADMIN, key="s-1", channel_id=MAIN, content="x", title="Chollo", source="x" * 99)
    assert world.bot.sent[0][0] == ADMIN and "Chollo" in world.bot.sent[0][1]
    await world.relay("La transacción sigue viva")
    assert list(await world.states()) == ["La transacción sigue viva"]


async def test_el_panel_las_ve_y_las_quita(world):
    from httpx import ASGITransport, AsyncClient

    from app.core.database import get_db
    from app.core.security import require_admin
    from app.main import app

    async def db():
        yield world.session

    await world.relay("s-1.2", "sin_confirmar", title="Chollo")
    await world.relay("s-2", "dudoso")
    app.dependency_overrides[get_db] = db
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            assert (await client.get("/v1/telegram/doubts")).status_code in (401, 403)
            assert (await client.post("/v1/telegram/doubts/s-1.2/reviewed")).status_code in (401, 403)
            app.dependency_overrides[require_admin] = lambda: SimpleNamespace(id="admin")
            item, _ = (await client.get("/v1/telegram/doubts")).json()
            assert (item["key"], item["title"], item["source"], item["state"]) == (
                "s-1.2", "Chollo", "auto", "sin_confirmar")
            assert (await client.post("/v1/telegram/doubts/s-1.2/reviewed")).status_code == 204
            assert [d["key"] for d in (await client.get("/v1/telegram/doubts")).json()] == ["s-2"]
            # Mientras se comprueba no se puede quitar.
            assert (await client.post("/v1/telegram/doubts/s-2/reviewed")).status_code == 404
    finally:
        app.dependency_overrides.clear()


async def test_el_aviso_mas_largo_cabe_en_un_mensaje(world):
    for n in range(50):
        await world.relay(f"k{n}", "no_salio" if n < 25 else "sin_confirmar", title=f"{n} " + "x" * 290)
    await world.check()
    [(_, text)] = world.bot.sent
    assert len(text) < 4096 and text.count("más") == 2
