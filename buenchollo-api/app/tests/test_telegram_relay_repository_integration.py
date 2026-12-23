"""Encargos del canal principal contra PostgreSQL real: quién publica cuando hay carreras."""

import asyncio
import uuid
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.config import get_settings
from app.modules.telegram.domain.exceptions import TelegramAlreadyPublished, TelegramPublicationInProgress
from app.modules.telegram.domain.models import TelegramRelay
from app.modules.telegram.infrastructure.relay_repository import TelegramRelayRepository

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

CONFLICTS = (TelegramAlreadyPublished, TelegramPublicationInProgress)


@pytest_asyncio.fixture
async def env():
    engine = create_async_engine(get_settings().database_url, connect_args={"statement_cache_size": 0})
    channel = f"test-{uuid.uuid4().hex[:12]}"

    def session():
        return AsyncSession(bind=engine, expire_on_commit=False)

    class Env:
        repo = TelegramRelayRepository(session)

        async def open(self, key, content="deal", base="b", **kwargs):
            return await self.repo.open(
                f"{channel}-{key}", channel_id=channel, content=content, service_base=base, **kwargs
            )

        async def states(self):
            async with session() as s:
                rows = await s.execute(select(TelegramRelay.key, TelegramRelay.state).where(TelegramRelay.channel_id == channel))
                return {key.removeprefix(f"{channel}-"): state for key, state in rows}

        async def age(self, minutes):
            async with session() as s:
                await s.execute(update(TelegramRelay).where(TelegramRelay.channel_id == channel).values(
                    created_at=datetime.now(timezone.utc) - timedelta(minutes=minutes),
                    updated_at=datetime.now(timezone.utc) - timedelta(minutes=minutes)))
                await s.commit()

    yield Env()
    async with session() as s:
        await s.execute(delete(TelegramRelay).where(TelegramRelay.channel_id == channel))
        await s.commit()
    await engine.dispose()


async def test_doble_clic_y_dos_claves_a_la_vez_dejan_un_solo_encargo(env):
    for keys in (["a"] * 6, [f"k{n}" for n in range(6)]):
        content = keys[0]
        results = await asyncio.gather(*(env.open(k, content) for k in keys), return_exceptions=True)
        won = [r for r in results if isinstance(r, str)]
        assert len(won) == 1
        assert all(isinstance(r, CONFLICTS) for r in results if not isinstance(r, str))


async def test_solo_un_proceso_da_cada_paso(env):
    key = await env.open("a")
    moved = await asyncio.gather(*(env.repo.move(key, {"llamando"}, "bot_enviando") for _ in range(5)))
    assert sorted(moved) == [False] * 4 + [True]
    assert not await env.repo.move(key, {"llamando"}, "enviado")


async def test_sin_servicio_empieza_en_el_bot(env):
    await env.open("a", base=None)
    assert await env.states() == {"a": "bot_enviando"}


@pytest.mark.parametrize("base, final", [("b", "enviado"), (None, "dudoso")])
async def test_lo_que_acaba_de_salir_no_se_repite_sin_confirmar(env, base, final):
    key = await env.open("a", base=base)
    await env.repo.move(key, {"llamando", "bot_enviando"}, final, message_id=5)
    for again in ("a", "b"):
        with pytest.raises(TelegramAlreadyPublished):
            await env.open(again)
    assert (await env.states())["b"] == "fallido"
    await env.open("c", confirmed=True)
    # Otro chollo no se ve afectado.
    await env.open("d", content="otro")


@pytest.mark.parametrize("base", ["b", None])
@pytest.mark.parametrize("confirmed", [True, False])
async def test_nadie_publica_mientras_el_mensajero_pueda_repetirlo(env, base, confirmed):
    """Ni el mensajero ni el bot: el dudoso y el nuevo llevan identificadores distintos."""
    key = await env.open("a")
    await env.repo.move(key, {"llamando"}, "dudoso")
    with pytest.raises(TelegramPublicationInProgress):
        await env.open("n", base=base, confirmed=confirmed)
    await env.open("otro", content="otro")
    await env.age(11)
    if not confirmed:
        # Sin nadie que lo haya mirado, una duda antigua sigue contando como publicada.
        with pytest.raises(TelegramAlreadyPublished):
            await env.open("n", base=base)
    else:
        assert await env.open("n", base=base, confirmed=True)


async def test_en_cuanto_se_sabe_que_no_salio_se_puede_publicar(env):
    key = await env.open("a")
    await env.repo.move(key, {"llamando"}, "dudoso")
    await env.repo.move(key, {"dudoso"}, "fallido")
    await env.open("b")


async def test_pasado_el_plazo_se_puede_volver_a_publicar(env):
    key = await env.open("a")
    await env.repo.move(key, {"llamando"}, "enviado", message_id=5)
    await env.age(11)
    await env.open("b")
    with pytest.raises(CONFLICTS):
        await env.open("a", confirmed=True)


async def test_un_fallido_se_reintenta_con_otra_clave_y_el_antiguo_no_revive(env):
    old = await env.open("a", base=None)
    await env.repo.move(old, {"bot_enviando"}, "fallido")
    new = await env.open("a")
    assert new != old
    assert not await env.repo.move(old, {"llamando", "bot_enviando"}, "enviado")
    with pytest.raises(TelegramPublicationInProgress):
        await env.open("b")
    assert await env.states() == {"a": "fallido", "a.2": "llamando"}


@pytest.mark.parametrize("base", ["b", None])
async def test_un_encargo_abandonado_pasa_a_dudoso_y_no_se_reanuda(env, base):
    old = await env.open("a", base=base)
    await env.age(9)
    with pytest.raises(TelegramPublicationInProgress):
        await env.open("b")
    await env.age(11)
    with pytest.raises(TelegramAlreadyPublished):
        await env.open("a")
    with pytest.raises(TelegramAlreadyPublished):
        await env.open("b")
    await env.open("c", confirmed=True)
    assert await env.states() == {"a": "dudoso", "b": "fallido", "c": "llamando"}
    assert not await env.repo.move(old, {"llamando", "bot_enviando"}, "enviado")
