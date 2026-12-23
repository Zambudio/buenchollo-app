"""Envíos dudosos contra PostgreSQL real: ninguno se queda sin resolver ni sin avisar."""

import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
import pytest_asyncio
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.config import Settings, get_settings
from app.modules.telegram.application.doubts import DoubtResolver, record_doubt
from app.modules.telegram.domain.models import TelegramDoubt, TelegramRelay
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
        await session.execute(delete(TelegramDoubt))
        await session.execute(delete(TelegramRelay))
        await session.commit()

    class World:
        def __init__(self):
            self.session, self.service, self.bot = session, Service(), Bot()
            self.relays = TelegramRelayRepository(lambda: AsyncSession(bind=engine, expire_on_commit=False))

        async def relay(self, key, state="dudoso", base="b", content="texto:x", age=0):
            when = datetime.now(timezone.utc) - timedelta(minutes=age)
            session.add(TelegramRelay(
                key=key, channel_id=MAIN, content=content, state=state, service_base=base, created_at=when, updated_at=when,
            ))
            await session.commit()

        async def doubt(self, title, key=None, source="auto"):
            await TelegramDoubtRepository(session).add(title=title, source=source, channel_kind="main", relay_key=key)
            await session.commit()

        async def check(self, minutes=0):
            now = datetime.now(timezone.utc) + timedelta(minutes=minutes)
            await DoubtResolver(session, SETTINGS, self.service, self.bot, now).run()

        async def statuses(self):
            session.expire_all()
            return {d.title: d.status for d in await session.scalars(select(TelegramDoubt))}

        async def relay_state(self, key):
            session.expire_all()
            return (await session.get(TelegramRelay, key)).state

    await clean()
    yield World()
    await clean()
    await session.close()
    await engine.dispose()


async def test_si_el_mensajero_lo_encuentra_o_lo_publica_no_hay_aviso(world):
    await world.relay("s-1")
    await world.doubt("Chollo", "s-1")
    world.service.answers["s-1"] = RelayAnswer("enviado", "b", 77)
    await world.check()
    assert await world.statuses() == {"Chollo": "confirmado"} and world.bot.sent == []
    assert (await world.session.get(TelegramRelay, "s-1")).message_id == 77
    assert await TelegramDoubtRepository(world.session).to_review() == []


@pytest.mark.parametrize("state", ["perdido", "rechazado"])
async def test_si_no_salio_se_marca_y_se_avisa_una_vez(world, state):
    await world.relay("s-1")
    await world.doubt("Chollo", "s-1")
    world.service.answers["s-1"] = RelayAnswer(state, "b", reason="no está en el canal")
    await world.check()
    await world.check()
    assert await world.statuses() == {"Chollo": "no_salio"}
    [(chat, text)] = world.bot.sent
    assert chat == str(OWNER) and "No han salido:\n• Chollo" in text
    # Ya se puede volver a publicar sin que el control de repetidos lo impida.
    assert await world.relay_state("s-1") == "fallido"
    assert await world.relays.open("p-9", channel_id=MAIN, content="texto:x", service_base="b") == "p-9"


async def test_varios_van_en_un_solo_aviso_cuando_se_resuelven_todos(world):
    for name, key in (("Uno", "s-1"), ("Dos", "s-2"), ("Tres", "s-3")):
        await world.relay(key, content=key)
        await world.doubt(name, key)
    world.service.answers = {
        "s-1": RelayAnswer("perdido", "b"), "s-2": RelayAnswer("dudoso", "b"),
        "s-3": RelayAnswer("dudoso", "b", final=False),
    }
    await world.check()
    assert world.bot.sent == [] and await world.statuses() == {"Uno": "no_salio", "Dos": "sin_confirmar", "Tres": "pendiente"}
    await world.check(minutes=21)
    [(_, text)] = world.bot.sent
    assert all(f"• {name}" in text for name in ("Uno", "Dos", "Tres"))


async def test_un_aviso_no_espera_sin_fin_a_los_demas(world):
    await world.doubt("Antiguo")
    await world.check()
    world.bot.sent.clear()
    await world.doubt("Otro")
    await world.relay("s-1")
    await world.doubt("Pendiente", "s-1")
    world.session.expire_all()
    pending = (await world.session.scalars(select(TelegramDoubt).where(TelegramDoubt.title == "Pendiente"))).one()
    await world.check()
    assert world.bot.sent == []
    pending.created_at = datetime.now(timezone.utc) + timedelta(minutes=25)
    await world.session.commit()
    await world.check(minutes=31)
    assert len(world.bot.sent) == 1 and "Otro" in world.bot.sent[0][1]


async def test_si_el_mensajero_no_contesta_se_espera_y_luego_se_avisa(world):
    await world.relay("s-1")
    await world.doubt("Chollo", "s-1")
    await world.check(minutes=10)
    assert await world.statuses() == {"Chollo": "pendiente"}
    await world.check(minutes=21)
    assert await world.statuses() == {"Chollo": "sin_confirmar"} and len(world.bot.sent) == 1


async def test_lo_que_envio_el_bot_no_se_le_pregunta_al_mensajero(world):
    await world.relay("s-1", state="llamando")
    assert await world.relays.move("s-1", {"llamando"}, "bot_enviando")
    assert await world.relays.move("s-1", {"bot_enviando"}, "dudoso")
    await world.doubt("Del bot", "s-1")
    await world.doubt("Sin encargo")
    await world.doubt("Nunca se abrió", "s-2")
    await world.check()
    assert set((await world.statuses()).values()) == {"sin_confirmar"} and world.service.asked == []
    assert len(world.bot.sent) == 1


@pytest.mark.parametrize("state, expected", [("enviado", "confirmado"), ("fallido", "no_salio")])
async def test_si_el_encargo_ya_lo_dice_no_hace_falta_preguntar(world, state, expected):
    """El worker cayó después de enviar: el encargo ya sabía cómo acabó."""
    await world.relay("s-1", state=state)
    await world.doubt("Chollo", "s-1")
    await world.check()
    assert await world.statuses() == {"Chollo": expected} and world.service.asked == []


async def test_un_envio_del_panel_a_medias_tambien_cuenta(world):
    await world.relay("p-1", state="llamando", age=11)
    await world.relay("p-2", state="llamando", age=11, content="texto:y")
    await world.relay("p-3", state="llamando", age=1, content="texto:z")
    # Otro intento ya lo dio por abandonado.
    await world.relays.open("p-4", channel_id=MAIN, content="texto:y", service_base="b", confirmed=True)
    assert await world.relay_state("p-2") == "dudoso"
    world.service.answers = {k: RelayAnswer("perdido", "b") for k in ("p-1", "p-2")}
    await world.check()
    await world.check()
    assert await world.statuses() == {"Una publicación del panel": "no_salio"}
    assert len(world.bot.sent) == 1 and world.bot.sent[0][1].count("•") == 2
    assert await world.relay_state("p-3") == "llamando"


async def test_nunca_se_queda_en_silencio(world):
    """Sin chat privado, o si no lo admite, va al grupo de administración."""
    world.bot.refuses = {str(OWNER), ADMIN}
    await world.doubt("Chollo")
    await world.check()
    assert world.bot.sent == []
    world.bot.refuses = {str(OWNER)}
    await world.check()
    world.service.owner = None
    await world.doubt("Otro")
    await world.check()
    assert [chat for chat, _ in world.bot.sent] == [ADMIN, ADMIN]


async def test_un_encargo_se_apunta_una_vez_y_revisado_no_avisa(world):
    await world.doubt("Chollo", "s-1")
    await world.doubt("Chollo otra vez", "s-1")
    repo = TelegramDoubtRepository(world.session)
    [doubt] = await repo.to_review()
    assert doubt.title == "Chollo" and await repo.mark_reviewed(doubt.id, datetime.now(timezone.utc))
    assert not await repo.mark_reviewed(str(uuid.uuid4()), datetime.now(timezone.utc))
    await world.session.commit()
    await world.check()
    assert await repo.to_review() == [] and world.bot.sent == []


async def test_si_no_se_puede_apuntar_avisa_en_el_momento(world):
    await record_doubt(world.session, world.bot, ADMIN, title="Chollo", source="x" * 99, channel_kind="main")
    assert world.bot.sent[0][0] == ADMIN and "Chollo" in world.bot.sent[0][1]
    await world.doubt("La transacción sigue viva")
    assert list(await world.statuses()) == ["La transacción sigue viva"]


async def test_el_panel_las_ve_y_las_quita(world):
    from httpx import ASGITransport, AsyncClient

    from app.core.database import get_db
    from app.core.security import require_admin
    from app.main import app

    async def db():
        yield world.session

    await world.doubt("Chollo")
    app.dependency_overrides[get_db] = db
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            assert (await client.get("/v1/telegram/doubts")).status_code in (401, 403)
            assert (await client.post(f"/v1/telegram/doubts/{uuid.uuid4()}/reviewed")).status_code in (401, 403)
            app.dependency_overrides[require_admin] = lambda: SimpleNamespace(id="admin")
            [item] = (await client.get("/v1/telegram/doubts")).json()
            assert (item["title"], item["source"], item["status"]) == ("Chollo", "auto", "pendiente")
            assert (await client.post(f"/v1/telegram/doubts/{item['id']}/reviewed")).status_code == 204
            assert (await client.get("/v1/telegram/doubts")).json() == []
            assert (await client.post(f"/v1/telegram/doubts/{uuid.uuid4()}/reviewed")).status_code == 404
    finally:
        app.dependency_overrides.clear()


async def test_el_aviso_mas_largo_cabe_en_un_mensaje(world):
    for n in range(50):
        await world.doubt(f"{n} " + "x" * 290)
    await world.session.execute(update(TelegramDoubt).where(TelegramDoubt.title < "3").values(status="no_salio"))
    await world.session.commit()
    await world.check()
    [(_, text)] = world.bot.sent
    assert len(text) < 4096 and text.count("más") == 2
