"""Buscar en otras tiendas contra PostgreSQL real."""

import asyncio
import random
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
import pytest_asyncio
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import get_settings
from app.modules.affiliates.application.feed_sync import AwinFeedSync
from app.modules.affiliates.domain.models import AffiliateProgram
from app.modules.affiliates.infrastructure.awin_client import map_feed_row
from app.modules.affiliates.infrastructure.repository import AffiliateRepository
from app.modules.deal_autopilot.domain.models import AutopilotState
from app.modules.products.application.preview_product_from_url import ProductProviderBusyError
from app.modules.products.domain.models import AmazonApiState
from app.modules.products.infrastructure import amazon_pace
from app.modules.store_search.application.amazon_source import AmazonSource
from app.modules.store_search.application.search import search_stores
from app.modules.store_search.domain.matching import Article
from app.modules.store_search.domain.models import StoreSearchCache, StoreSearchClick
from app.modules.store_search.domain.ports import StoreOffer, StoreResult
from app.modules.store_search.infrastructure import awin_source
from app.modules.store_search.infrastructure.awin_source import MAX_CONCURRENT, AwinCatalogSource
from app.modules.store_search.infrastructure.repository import (
    BUSY,
    OVER_LIMIT,
    PAUSED,
    TAKEN,
    StoreSearchRepository,
)

pytestmark = pytest.mark.integration
NOW = datetime.now(timezone.utc)
OLD = NOW - timedelta(hours=70)


@pytest_asyncio.fixture
async def factory():
    """Sesiones independientes (hace falta más de una a la vez); limpia al salir."""
    engine = create_async_engine(get_settings().database_url, connect_args={"statement_cache_size": 0})
    make = async_sessionmaker(engine, expire_on_commit=False)

    async def clean():
        async with make() as s:
            for model in (AmazonApiState, StoreSearchCache, StoreSearchClick):
                await s.execute(delete(model))
            await s.execute(update(AutopilotState).values(amazon_backoff_until=None))
            await s.commit()

    await clean()
    try:
        yield make
    finally:
        await clean()
        await engine.dispose()


async def _take(factory, limit=5, now=NOW) -> str:
    async with factory() as s:
        turn = await StoreSearchRepository(s).take_amazon_turn(limit, now)
        await s.commit()
        return turn


async def _free_turn(factory):
    async with factory() as s:
        await s.execute(update(AmazonApiState).values(next_call_at=None))
        await s.commit()


# ── Cuota ───────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_de_varios_procesos_a_la_vez_solo_pasa_uno(factory):
    turns = await asyncio.gather(*(_take(factory) for _ in range(5)))
    assert sorted(turns) == [BUSY] * 4 + [TAKEN]


@pytest.mark.asyncio
async def test_el_tope_diario_sobrevive_y_se_renueva_al_dia_siguiente(factory):
    for expected in (TAKEN, TAKEN, OVER_LIMIT):
        assert await _take(factory, limit=2) == expected
        await _free_turn(factory)
    assert await _take(factory, limit=2, now=NOW + timedelta(days=1)) == TAKEN


@pytest.mark.asyncio
async def test_con_tope_cero_no_se_llama(factory):
    assert await _take(factory, limit=0) == OVER_LIMIT


@pytest.mark.asyncio
async def test_una_publicacion_reserva_turno_y_el_buscador_espera(factory):
    url = get_settings().database_url
    assert await asyncio.to_thread(amazon_pace._take_turn, url) <= 0
    assert await _take(factory) == BUSY
    # Otra publicación se pone detrás de la primera, no del buscador.
    assert 0 < await asyncio.to_thread(amazon_pace._take_turn, url) <= amazon_pace.SECONDS_PER_CALL


@pytest.mark.asyncio
async def test_una_publicacion_espera_como_mucho_una_busqueda(factory):
    assert await _take(factory) == TAKEN
    wait = await asyncio.to_thread(amazon_pace._take_turn, get_settings().database_url)
    assert 0 < wait <= amazon_pace.SECONDS_PER_CALL


@pytest.mark.asyncio
async def test_no_se_busca_mientras_amazon_frena_a_la_publicacion_automatica(factory):
    async with factory() as s:
        if await s.get(AutopilotState, 1) is None:
            s.add(AutopilotState(id=1))
            await s.flush()
        await s.execute(update(AutopilotState).values(amazon_backoff_until=NOW + timedelta(minutes=5)))
        await s.commit()
    assert await _take(factory) == PAUSED


@pytest.mark.asyncio
async def test_cada_429_dobla_la_espera_y_una_respuesta_la_quita(factory):
    await _take(factory)
    for minutes in (10, 20, 40, 80, 120, 120):
        async with factory() as s:
            await StoreSearchRepository(s).back_off_amazon(NOW)
            await s.commit()
            state = await s.get(AmazonApiState, 1, populate_existing=True)
            assert state.search_backoff_until == NOW + timedelta(minutes=minutes)
    await _free_turn(factory)
    assert await _take(factory) == PAUSED
    async with factory() as s:
        await StoreSearchRepository(s).amazon_answered()
        await s.commit()
    assert await _take(factory) == TAKEN


# ── Amazon: caché y peticiones simultáneas ──────────────────────────────────

class FakeAmazon:
    def __init__(self, found=None, error=None):
        self.calls, self.found, self.error = 0, found or [], error

    def _get_token(self):
        return "t"

    def search(self, query):
        self.calls += 1
        if self.error:
            raise self.error
        return self.found


def _found(title="Sony WH-1000XM5", price="227.00", used="186.13"):
    return Article(title, "Sony"), StoreOffer(
        title=title, url="https://www.amazon.es/dp/B09Y2MYL5C?tag=x", price=Decimal(price), used_price=Decimal(used),
        in_stock=True, image_url="https://m.media-amazon.com/a.jpg",
    )


@pytest.mark.asyncio
async def test_la_segunda_busqueda_sale_de_la_cache_hasta_una_hora(factory):
    amazon, now = FakeAmazon([_found()]), [NOW]
    source = AmazonSource(amazon, factory, 10, clock=lambda: now[0])
    first = await source.search("sony wh 1000xm5")
    assert (first.status, first.offers[0].used_price) == ("ok", Decimal("186.13"))
    now[0] = NOW + timedelta(minutes=59)
    assert await source.search("sony wh 1000xm5") == first
    assert amazon.calls == 1
    now[0] = NOW + timedelta(minutes=61)
    await _free_turn(factory)
    assert (await source.search("sony wh 1000xm5")).updated_at == now[0]
    assert amazon.calls == 2


@pytest.mark.asyncio
async def test_diez_personas_a_la_vez_gastan_una_llamada(factory):
    amazon = FakeAmazon([_found()])
    source = AmazonSource(amazon, factory, 10)
    results = await asyncio.gather(*(source.search("sony wh 1000xm5") for _ in range(10)))
    assert {r.status for r in results} == {"ok"}
    assert amazon.calls == 1


@pytest.mark.asyncio
async def test_en_otro_proceso_espera_el_turno_y_aprovecha_su_respuesta(factory):
    amazon = FakeAmazon([_found()])
    sources = [AmazonSource(amazon, factory, 10) for _ in range(2)]
    results = await asyncio.gather(*(s.search("sony wh 1000xm5") for s in sources))
    assert [r.status for r in results] == ["ok", "ok"]
    assert amazon.calls == 1


@pytest.mark.asyncio
async def test_al_llegar_al_tope_avisa_sin_llamar(factory):
    amazon = FakeAmazon([_found()])
    source = AmazonSource(amazon, factory, 1)
    assert (await source.search("sony wh 1000xm5")).status == "ok"
    await _free_turn(factory)
    assert (await source.search("sony wh 1000xm4")).status == "limit"
    assert (await source.search("sony wh 1000xm5")).status == "ok"  # lo ya buscado sigue
    assert amazon.calls == 1


@pytest.mark.asyncio
async def test_un_429_frena_al_buscador_y_no_a_las_publicaciones(factory):
    amazon = FakeAmazon(error=ProductProviderBusyError("429", rate_limited=True))
    source = AmazonSource(amazon, factory, 10)
    assert (await source.search("sony wh 1000xm5")).status == "unavailable"
    await _free_turn(factory)
    assert (await source.search("sony wh 1000xm5")).status == "unavailable"
    assert amazon.calls == 1
    async with factory() as s:
        paused = (await s.execute(select(AutopilotState.amazon_backoff_until))).scalar()
    assert paused is None


# ── Catálogo de Awin ────────────────────────────────────────────────────────

def _row(program_id, key, title, brand, category, price, **extra):
    return {
        "id": str(uuid.uuid4()), "program_id": program_id, "feed_id": "90001", "generation": 1, "product_key": key,
        "title": title, "brand": brand, "category": category, "price": price, "currency": "EUR", "in_stock": True,
        "condition": "New", "tracking_url": f"https://www.awin1.com/pclick.php?p={key}", "specs": {},
        "imported_at": NOW, "provider_updated_at": NOW - timedelta(hours=27), **extra,
    }


@asynccontextmanager
async def _catalog(factory, *, updated_at=None, **program_values):
    advertiser = str(900000 + random.randrange(99999))
    values = {"enabled": True, "membership_status": "joined", **program_values}
    async with factory() as s:
        program = AffiliateProgram(
            network="awin", advertiser_id=advertiser, name="Coolmod", domains=["x.example.com"],
            feeds=[{"feed_id": "90001", "selected": True, "generation": 1}], **values,
        )
        s.add(program)
        await s.flush()
        rows = [
            _row(program.id, "1", 'Samsung Galaxy S25 6.2" 12GB 256GB 5G Gris', "Samsung", "Smartphones", 1024.95),
            _row(program.id, "2", 'Samsung Galaxy S25 6.2" 12GB 512GB 5G Gris', "Samsung", "Smartphones", 853.95),
            _row(program.id, "3", 'Samsung Galaxy S25 6.2" 12GB 128GB', "Samsung", "Smartphones", 604.95, in_stock=False),
            _row(program.id, "4", 'Samsung Galaxy S25 Ultra 6.9" 256GB', "Samsung", "Smartphones", 900),
            _row(program.id, "5", "Nevox Samsung Galaxy S25 Con Tapa", "Nevox", "Fundas y Protectores de Pantalla", 12.95),
            _row(program.id, "6", "Logitech M185 Inalámbrico", "Logitech", "Ratones", 12.5),
            _row(program.id, "7", "Logitech M170", "Logitech", "Ratones", 9, tracking_url="https://malo.com/x"),
            _row(program.id, "8", "Logitech G502 Hero", "Logitech", "Ratones", 40, condition="Refurbished"),
        ]
        if updated_at:
            rows = [{**row, "provider_updated_at": updated_at} for row in rows]
        await AffiliateRepository(s).insert_feed_rows(rows)
        await s.commit()
        program_id = program.id
    try:
        yield AwinCatalogSource(advertiser, factory, asyncio.Semaphore(MAX_CONCURRENT))
    finally:
        async with factory() as s:
            await s.execute(delete(AffiliateProgram).where(AffiliateProgram.id == program_id))
            await s.commit()


@pytest.mark.asyncio
async def test_catalogo_por_precio_con_lo_agotado_al_final_y_sin_otros_modelos(factory):
    async with _catalog(factory) as source:
        result = await source.search("galaxy s25")
    assert (result.status, result.name, result.updated_at) == ("ok", "Coolmod", NOW - timedelta(hours=27))
    assert [(o.price, o.in_stock) for o in result.offers] == [
        (Decimal("853.95"), True), (Decimal("1024.95"), True), (Decimal("604.95"), False),
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(("query", "titles"), [
    ("galaxy s25 512gb", ['Samsung Galaxy S25 6.2" 12GB 512GB 5G Gris']),
    ("raton logitech", ["Logitech M185 Inalámbrico", "Logitech G502 Hero"]),  # por categoría; sin el enlace ajeno
    ("raton logtech", ["Logitech M185 Inalámbrico", "Logitech G502 Hero"]),  # errata
    ("movil samsung s25 512gb", ['Samsung Galaxy S25 6.2" 12GB 512GB 5G Gris']),
    ("movil samsung s25 ultra", ['Samsung Galaxy S25 Ultra 6.9" 256GB']),
    ("playstation 5", []),
])
async def test_busquedas_en_el_catalogo(factory, query, titles):
    async with _catalog(factory) as source:
        result = await source.search(query)
    assert [o.title for o in result.offers] == titles
    assert result.status == ("ok" if titles else "empty")


@pytest.mark.asyncio
@pytest.mark.parametrize("values", [
    {"enabled": False}, {"membership_status": "suspended"}, {"updated_at": NOW - timedelta(days=4)},
])
async def test_un_catalogo_viejo_o_un_programa_sin_permiso_no_se_ensena(factory, values):
    async with _catalog(factory, **values) as source:
        assert (await source.search("galaxy s25")).status == "unavailable"


async def _add(factory, source, rows):
    async with factory() as s:
        program = (await s.execute(
            select(AffiliateProgram.id).where(AffiliateProgram.advertiser_id == source._advertiser_id)
        )).scalar_one()
        await AffiliateRepository(s).insert_feed_rows([_row(program, *row[:5], **(row[5] if len(row) > 5 else {})) for row in rows])
        await s.commit()


@pytest.mark.asyncio
async def test_regresion_muchas_fundas_mas_baratas_no_tapan_el_producto(factory):
    async with _catalog(factory) as source:
        await _add(factory, source, [
            *[(f"f{i}", f"Funda iPhone 15 modelo {i}", "Nevox", "Fundas y Protectores de Pantalla", 9.95) for i in range(450)],
            ("m", 'Apple iPhone 15 6.1" 6GB 128GB', "Apple", "Smartphones", 699),
        ])
        result = await source.search("iphone 15")
    assert (result.status, [o.price for o in result.offers]) == ("ok", [Decimal("699")])


@pytest.mark.asyncio
async def test_regresion_cada_articulo_lleva_su_propia_hora(factory):
    old = NOW - timedelta(hours=70)
    async with _catalog(factory) as source:
        await _add(factory, source, [
            ("v", 'Apple iPhone 15 6.1" 128GB', "Apple", "Smartphones", 699, {"provider_updated_at": old}),
        ])
        result = await source.search("iphone 15")
    assert [o.updated_at for o in result.offers] == [old]


@pytest.mark.asyncio
@pytest.mark.parametrize("query", ["ps5", "playstation 5"])
async def test_la_consola_va_antes_que_veinte_juegos_mas_baratos(factory, query):
    async with _catalog(factory) as source:
        await _add(factory, source, [
            *[(f"j{i}", f"Juego Número {i} PS5", "Sony", "Playstation 5", 20 + i) for i in range(20)],
            ("c", "Sony PlayStation 5 Slim 1TB", "Sony", "Playstation 5", 549, {"in_stock": False}),
        ])
        result = await search_stores(query, source, [source])
    offers = [offer for _, offer in result.offers]
    assert (offers[0].title, offers[1].price, len(offers)) == ("Sony PlayStation 5 Slim 1TB", Decimal("20"), 12)


@pytest.mark.asyncio
@pytest.mark.parametrize(("query", "console"), [
    ("switch 2", "Nintendo Switch 2"), ("nintendo switch 2", "Nintendo Switch 2"), ("ps 5", "Sony PlayStation 5 Slim 1TB"),
    ("ps5", "Sony PlayStation 5 Slim 1TB"), ("xbox", "Microsoft Xbox Series S 512GB"),
])
async def test_la_consola_sale_se_escriba_como_se_escriba(factory, query, console):
    async with _catalog(factory) as source:
        await _add(factory, source, [
            *[(f"n{i}", f"Juego {i} Nintendo Switch 2", "Nintendo", "Juegos", 20 + i) for i in range(14)],
            *[(f"p{i}", f"Juego {i} PS5", "Sony", "Juegos", 20 + i) for i in range(14)],
            *[(f"x{i}", f"Mando Xbox {i}", "Microsoft", "Mandos", 20 + i) for i in range(14)],
            ("c1", "Nintendo Switch 2", "Nintendo", "Consolas", 449),
            ("c2", "Sony PlayStation 5 Slim 1TB", "Sony", "Consolas", 549),
            ("c3", "Microsoft Xbox Series S 512GB", "Microsoft", "Consolas", 349),
        ])
        result = await search_stores(query, _Nothing(), [source])
    assert (result.offers[0][1].title, len(result.offers)) == (console, 12)


@pytest.mark.asyncio
@pytest.mark.parametrize(("query", "price"), [
    ("god of war ps5", 39), ("mando ps5", 69), ("cargador iphone 15", 12), ("iphone 15", 699),
])
async def test_los_lotes_de_consola_no_tapan_lo_que_se_busca(factory, query, price):
    async with _catalog(factory) as source:
        await _add(factory, source, [
            *[(f"l{i}", f"PlayStation 5 Slim + God of War + Mando {i}", "Sony", "Consolas", 499 + i) for i in range(14)],
            ("j", "God of War Ragnarok PS5", "Sony", "Juegos", 39),
            ("m", "Mando DualSense PS5", "Sony", "Mandos", 69),
            ("k", "Cargador iPhone 15 20W", "Genérico", "", 12),
            ("i", "Apple iPhone 15 128GB", "Apple", "Smartphones", 699),
        ])
        result = await search_stores(query, _Nothing(), [source])
    assert result.offers[0][1].price == Decimal(price)


# ── Caché de los catálogos ──────────────────────────────────────────────────

@pytest.fixture
def reads(monkeypatch):
    """Lecturas del catálogo que llegan a la base de datos."""
    done, search_feed = [], AffiliateRepository.search_feed

    async def counting(self, *args, **kwargs):
        done.append(kwargs["offset"])
        return await search_feed(self, *args, **kwargs)

    monkeypatch.setattr(AffiliateRepository, "search_feed", counting)
    return done


@pytest.mark.asyncio
@pytest.mark.parametrize("query", ["galaxy s25", "rtx 5090"])
async def test_repetir_una_busqueda_no_vuelve_a_leer_el_catalogo_durante_un_rato(factory, reads, query):
    now = [NOW]
    async with _catalog(factory) as source:
        source._clock = lambda: now[0]
        first = await source.search(query)
        count = len(reads)
        now[0] = NOW + timedelta(minutes=14)
        assert await source.search(query) == first
        assert len(reads) == count
        now[0] = NOW + timedelta(minutes=16)
        assert await source.search(query) == first
        assert len(reads) == 2 * count


@pytest.mark.asyncio
async def test_lo_guardado_conserva_la_hora_de_sus_precios_y_caduca_con_ellos(factory, reads):
    now, updated = [NOW], NOW - timedelta(hours=71, minutes=55)
    async with _catalog(factory, updated_at=updated) as source:
        source._clock = lambda: now[0]
        await source.search("galaxy s25")
        now[0] = NOW + timedelta(minutes=4)
        kept = await source.search("galaxy s25")
        assert (kept.updated_at, kept.offers[0].updated_at, len(reads)) == (updated, updated, 1)
        now[0] = NOW + timedelta(minutes=6)  # el catálogo ya pasa de 72 h
        assert (await source.search("galaxy s25")).status == "unavailable"


@pytest.mark.asyncio
async def test_no_se_guardan_los_fallos_ni_una_tienda_sin_permiso(factory):
    async with _catalog(factory, enabled=False) as source:
        assert (await source.search("galaxy s25")).status == "unavailable"
        async with factory() as s:
            await s.execute(
                update(AffiliateProgram).where(AffiliateProgram.advertiser_id == source._advertiser_id).values(enabled=True)
            )
            await s.commit()
        source._open_session = lambda: (_ for _ in ()).throw(RuntimeError("caída"))
        with pytest.raises(RuntimeError):
            await source.search("galaxy s25")
        source._open_session = factory
        assert (await source.search("galaxy s25")).status == "ok"


@pytest.mark.asyncio
async def test_la_cache_tiene_tope_y_olvida_lo_mas_antiguo(factory, reads, monkeypatch):
    monkeypatch.setattr(awin_source, "MAX_CACHED", 2)
    async with _catalog(factory) as source:
        for query in ("galaxy s25", "raton logitech", "rtx 5090"):
            await source.search(query)
        assert list(source._cache) == ["raton logitech", "rtx 5090"]


@pytest.mark.asyncio
async def test_peticiones_iguales_a_la_vez_leen_una_sola_vez(factory, reads):
    async with _catalog(factory) as source:
        results = await asyncio.gather(*(source.search("galaxy s25") for _ in range(10)))
    assert ({r.status for r in results}, len(reads), source._running) == ({"ok"}, 1, {})


@pytest.mark.asyncio
async def test_si_se_va_quien_la_empezo_los_demas_reciben_su_respuesta(factory, reads):
    async with _catalog(factory) as source:
        first, second = (asyncio.create_task(source.search("galaxy s25")) for _ in range(2))
        await asyncio.sleep(0)
        first.cancel()
        assert (await second).status == "ok"
        assert len(reads) == 1


@pytest.mark.asyncio
async def test_si_no_queda_nadie_esperando_la_lectura_se_corta_y_suelta_su_hueco(factory):
    async with _catalog(factory) as source:
        opened, release = asyncio.Event(), asyncio.Event()

        @asynccontextmanager
        async def slow():
            opened.set()
            await release.wait()
            yield

        source._open_session = slow
        alone = asyncio.create_task(source.search("galaxy s25"))
        await opened.wait()
        assert source._slots._value == MAX_CONCURRENT - 1
        alone.cancel()
        with pytest.raises(asyncio.CancelledError):
            await alone
        source._open_session = factory
        # Quien llega justo entonces empieza de nuevo: no hereda la cancelada.
        assert (await source.search("galaxy s25")).status == "ok"
        assert source._slots._value == MAX_CONCURRENT


# ── Sincronización y panel a la vez ─────────────────────────────────────────

@pytest.mark.asyncio
@pytest.mark.parametrize("fails", [False, True])
async def test_lo_que_se_marca_en_el_panel_durante_una_descarga_no_se_pierde(factory, fails):
    listed = [
        {"advertiser_id": None, "feed_id": feed_id, "name": feed_id, "last_imported": "2026-12-23 03:00:00", "url": "https://x"}
        for feed_id in ("90001", "90002")
    ]
    async with _catalog(factory) as source:
        for row in listed:
            row["advertiser_id"] = source._advertiser_id
        loop = asyncio.get_running_loop()

        async def panel():
            async with factory() as s:
                program = await AffiliateRepository(s).program_by_advertiser("awin", source._advertiser_id)
                program.feeds = [{**f, "selected": f["feed_id"] == "90002"} for f in program.feeds]
                await s.commit()

        class Client:
            feeds_configured, secrets = True, ()

            def feed_list(self):
                return listed

            def download_feed(self, url, path):
                asyncio.run_coroutine_threadsafe(panel(), loop).result(10)
                if fails:
                    raise RuntimeError("caída")

            def iter_feed_file(self, path):
                return iter([{"product_key": "n", "title": "Nuevo", "currency": "EUR", "price": 1, "specs": {}}])

        async with factory() as s:
            program = await AffiliateRepository(s).program_by_advertiser("awin", source._advertiser_id)
            await AwinFeedSync(AffiliateRepository(s), Client()).run(program_id=program.id)
        async with factory() as s:
            feeds = (await AffiliateRepository(s).program_by_advertiser("awin", source._advertiser_id)).feeds
    assert {f["feed_id"]: f["selected"] for f in feeds} == {"90001": False, "90002": True}
    assert feeds[0]["last_status"] == ("error" if fails else "ok")


@pytest.mark.asyncio
async def test_como_mucho_dos_consultas_a_la_vez_entre_todos_los_catalogos(factory):
    open_now = most = 0

    @asynccontextmanager
    async def counting():
        nonlocal open_now, most
        open_now += 1
        most = max(most, open_now)
        try:
            async with factory() as s:
                yield s
        finally:
            open_now -= 1

    async with _catalog(factory) as source, _catalog(factory) as another:
        another._slots = source._slots  # como en `factory.other_sources`
        source._open_session = another._open_session = counting
        results = await asyncio.gather(*(s.search("galaxy s25") for s in (source, another) for _ in range(5)))
    assert {r.status for r in results} == {"ok"}
    assert most == 2


@pytest.mark.asyncio
async def test_regresion_los_volantes_caros_no_tapan_la_consola(factory):
    async with _catalog(factory) as source:
        await _add(factory, source, [
            *[(f"v{i}", f"Volante Thrustmaster T{i} PS5", "Thrustmaster", "Volantes", 160 + i) for i in range(14)],
            ("c", "Sony PlayStation 5 Slim 1TB", "Sony", "Playstation 5", 549),
        ])
        result = await source.search("ps5")
    assert result.offers[0].title == "Sony PlayStation 5 Slim 1TB"


@pytest.mark.asyncio
async def test_regresion_miles_de_articulos_que_no_valen_no_se_leen_enteros(factory, monkeypatch):
    reads, search_feed = [], AffiliateRepository.search_feed

    async def counting(self, *args, **kwargs):
        reads.append(kwargs["offset"])
        return await search_feed(self, *args, **kwargs)

    monkeypatch.setattr(AffiliateRepository, "search_feed", counting)
    async with _catalog(factory) as source:
        await _add(factory, source, [
            (f"p{i}", f"COOLPC Gamer {i} - Ryzen 7 / GeForce RTX 5070", "COOLPC", "COOLPC Gaming", 1500) for i in range(2500)
        ])
        result = await source.search("rtx 5070")
    # No se ha llegado a mirar todo: no se puede afirmar que la tienda no lo tiene.
    assert (result.status, len(reads)) == ("incomplete", 10)


@pytest.mark.asyncio
async def test_regresion_no_se_niega_un_producto_que_la_tienda_si_tiene(factory):
    systems = [
        (f"p{i}", f"COOLPC Gamer {i} - Ryzen 7 / GeForce RTX 5070", "COOLPC", "COOLPC Gaming", 500) for i in range(2100)
    ]
    card = ("t", "Gigabyte GeForce RTX 5070 Windforce 12GB", "Gigabyte", "Tarjetas Gráficas", 650)
    async with _catalog(factory) as source:
        await _add(factory, source, [*systems, card])
        assert (await source.search("rtx 5070")).status == "incomplete"
        assert (await source.search("rtx 5090")).status == "empty"  # de este sí se ha mirado todo
        found = await source.search("gigabyte rtx 5070")
    assert (found.status, len(found.offers)) == ("ok", 1)


@pytest.mark.asyncio
async def test_generica_ensena_antes_el_producto_que_sus_recambios(factory):
    spares = [
        (f"r{i}", f"Aro Interior Puerta Lavadora Balay {i}", "Balay", "Electrodomésticos > Recambios", 50) for i in range(300)
    ]
    async with _catalog(factory, restrictions={"marketplace": True}) as source:
        await _add(factory, source, [
            *spares,
            ("l1", "Lavadora Balay 3TS993BP, 9 kg", "Balay", "Electrodomésticos > Lavadoras", 416),
            ("l2", "Lavadora Svan SL7205, 7 kg", "Svan", "Electrodomésticos > Lavadoras", 202, {"in_stock": False}),
        ])
        found = await search_stores("lavadora", _Nothing(), [source])
        assert [o.price for _, o in found.offers[:3]] == [Decimal(416), Decimal(202), Decimal(50)]
        exact = await source.search("aro lavadora balay 7")
        spare = await source.search("recambio lavadora")
    assert [(o.price, o.main) for o in exact.offers] == [(Decimal(50), False)]
    assert {(o.price, o.main) for o in spare.offers} == {(Decimal(50), False)}


@pytest.mark.asyncio
async def test_regresion_buscar_solo_una_marca_empieza_por_lo_suyo_mas_barato(factory):
    """«corsair» empezaba por un PC de 2.199 € de otra marca, y «asus» por un lote de placa."""
    async with _catalog(factory) as source:
        await _add(factory, source, [
            ("c1", "Corsair Vengeance DDR5 32GB", "Corsair", "Memorias RAM", 120),
            ("c2", "Corsair AF120 Ventilador", "Corsair", "Ventiladores", 9),
            ("c3", "Corsair iCUE COOLPC Gamer", "COOLPC", "COOLPC Gaming", 2200),
            ("c4", "Corsair RM750 + Placa B850", None, "Lotes", 320),
        ])
        found = await search_stores("corsair", _Nothing(), [source])
    assert [o.price for _, o in found.offers][:2] == [Decimal(9), Decimal(120)]


class _Nothing:
    key, name = "amazon", "Amazon"

    async def search(self, query):
        return StoreResult("amazon", "Amazon", "empty")


@pytest.mark.asyncio
async def test_una_tienda_con_disponibilidad_por_confirmar_no_afirma_que_haya(factory):
    async with _catalog(factory) as source:
        source.unconfirmed = True
        offers = (await source.search("samsung galaxy s25")).offers
        assert [(o.in_stock, o.unconfirmed) for o in offers] == [(None, True), (None, True), (False, True)]
        source.unconfirmed = False
        offers = (await source.search("galaxy s25")).offers
    assert [(o.in_stock, o.unconfirmed) for o in offers] == [(True, False), (True, False), (False, False)]


@pytest.mark.asyncio
async def test_catalogo_de_samsung_los_moviles_no_son_relojes(factory):
    """«galaxy watch ultra» enseñaba el S25 Ultra: Samsung lo clasifica como reloj."""
    web, watches = "https://www.samsung.com/es/", "Clothing & Accessories > Jewellery & Watches > Watches"
    feed = [
        ("m1", "Samsung Galaxy S25 Ultra - Negro", "smartphones/galaxy-s25/galaxy-s25-ultra/buy/", 1100),
        ("m2", "Samsung Galaxy Buds3 Pro - Plata", "audio-sound/galaxy-buds/galaxy-buds3-pro/buy/", 150),
        ("m3", "Samsung Galaxy Watch Ultra (LTE, 47mm)", "watches/galaxy-watch/galaxy-watch-ultra/buy/", 499),
        ("m4", "Samsung Galaxy Watch8 (Bluetooth, 44 mm)", "watches/galaxy-watch/galaxy-watch8/buy/", 299),
    ]
    async with _catalog(factory) as source:
        rows = [
            map_feed_row({
                "aw_product_id": key, "product_name": title, "brand_name": "Samsung", "merchant_category": watches,
                "merchant_deep_link": web + path, "search_price": str(price),
            })
            for key, title, path, price in feed
        ]
        await _add(factory, source, [
            (r["product_key"], r["title"], r["brand"], r["category"], r["price"], {"merchant_url": r["merchant_url"]})
            for r in rows
        ])
        assert [o.title for o in (await source.search("galaxy watch ultra")).offers] == [feed[2][1]]
        assert [o.title for o in (await source.search("galaxy watch")).offers] == [feed[3][1], feed[2][1]]


@pytest.mark.asyncio
async def test_catalogo_de_samsung_sin_correas_seguros_ni_enlaces_a_la_portada(factory):
    web = "https://www.samsung.com/es/"
    async with _catalog(factory) as source:
        await _add(factory, source, [
            ("b", "Samsung Galaxy Watch8 | Watch8 Classic Sport Band (S/M)", "Samsung", "Watches", 35.43,
             {"merchant_url": f"{web}mobile-accessories/galaxy-watch8-sport-band/"}),
            ("s", "Samsung Galaxy Watch8 Plan Mensual", "Samsung", "Care", 3.99, {"merchant_url": web}),
            ("w", "Samsung Galaxy Watch8 (Bluetooth, 40 mm)", "Samsung", "Watches", 299,
             {"merchant_url": f"{web}watches/galaxy-watch/galaxy-watch8-40mm/buy/", "delivery_cost": "0"}),
            ("r", "Samsung Galaxy Watch8 Reacondicionado", "Samsung", "Watches", 310, {"delivery_cost": "5 EUR"}),
        ])
        result = await source.search("galaxy watch8")
    assert [(o.price, o.shipping, o.refurbished) for o in result.offers] == [
        (Decimal("299"), Decimal(0), False), (Decimal("310"), Decimal(5), True),
    ]


# ── Limpieza y clics ────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_la_limpieza_vacia_la_cache_y_solo_los_clics_antiguos(factory):
    async with factory() as s:
        repo = StoreSearchRepository(s)
        await repo.save("x", [], NOW)
        await repo.add_click("amazon", NOW.date())
        await repo.add_click("amazon", NOW.date())
        await repo.add_click("amazon", NOW.date() - timedelta(days=800))
        await repo.delete_expired()
        await s.commit()
        assert (await s.execute(select(StoreSearchCache))).first() is None
        assert (await s.execute(select(StoreSearchClick.clicks))).scalars().all() == [2]


# ── HTTP ────────────────────────────────────────────────────────────────────

def test_http_busqueda_y_clic(integration_client, monkeypatch):
    from app.modules.store_search import factory as stores

    class Fixed:
        key, name = "amazon", "Amazon"

        async def search(self, query):
            return StoreResult("amazon", "Amazon", "ok", NOW, [_found()[1]])

    class Awin(Fixed):
        key, name = "awin-2", "Otra"

        async def search(self, query):
            offer = StoreOffer(
                "Sony WH-1000XM5", "https://www.awin1.com/pclick.php?p=9", Decimal("300"), shipping=Decimal("3.94"), unconfirmed=True,
                updated_at=OLD,
            )
            return StoreResult("awin-2", "Otra", "ok", NOW, [offer])

    class Broken(Fixed):
        key, name = "awin-1", "Coolmod"

        async def search(self, query):
            raise RuntimeError("caída")

    monkeypatch.setattr(stores, "amazon_source", Fixed)
    monkeypatch.setattr(stores, "other_sources", lambda: [Broken(), Awin()])
    assert integration_client.get("/v1/store-search/status").json() == {"enabled": True}
    assert integration_client.get("/v1/store-search", params={"query": "sony"}).status_code == 405
    headers = {"CF-Connecting-IP": "192.0.2.77"}
    body = integration_client.post("/v1/store-search", json={"query": "Sony WH-1000XM5"}, headers=headers).json()
    assert body["stores"][0] == {"key": "awin-1", "name": "Coolmod", "status": "unavailable", "updated_at": None}
    assert datetime.fromisoformat(body["offers"][0]["updated_at"]) == OLD
    assert (body["offers"][0]["price"], body["offers"][0]["shipping"]) == ("300", "3.94")
    assert body["offers"][0]["unconfirmed"] is True
    offer = body["amazon"]["offers"][0]
    assert (offer["new_price"], offer["used_price"], offer["refurbished"]) == ("227.00", "186.13", False)

    click = {"store": "amazon", "url": offer["url"], "token": offer["click_token"]}
    assert integration_client.post("/v1/store-search/click", json=click, headers=headers).status_code == 204
    forged = {**click, "url": "https://malo.example.com"}
    assert integration_client.post("/v1/store-search/click", json=forged, headers=headers).status_code == 400

    codes = [
        integration_client.post("/v1/store-search", json={"query": "sony"}, headers=headers).status_code for _ in range(6)
    ]
    assert codes == [200] * 5 + [429]
    other = {"CF-Connecting-IP": "192.0.2.78"}
    assert integration_client.post("/v1/store-search", json={"query": "a@b.com"}, headers=other).status_code == 400


def test_el_aviso_por_confirmar_se_configura_por_tienda(monkeypatch):
    from app.modules.store_search import factory as stores

    def flags(**values):
        settings = get_settings().model_copy(update=values)
        monkeypatch.setattr(stores, "get_settings", lambda: settings)
        return {source.key: source.unconfirmed for source in stores.other_sources.__wrapped__()}

    assert flags(store_search_awin_advertisers="124624, 21707,25399") == {
        "awin-124624": False, "awin-21707": False, "awin-25399": True,  # Carrefour, si algún día se activa
    }
    assert flags(store_search_unconfirmed_advertisers="") == {"awin-124624": False}


def test_http_apagado(integration_client):
    from app.core.config import get_settings as dependency

    app = integration_client.app
    app.dependency_overrides[dependency] = lambda: dependency().model_copy(update={"store_search_enabled": False})
    try:
        headers = {"CF-Connecting-IP": "192.0.2.79"}
        assert integration_client.get("/v1/store-search/status").json() == {"enabled": False}
        assert integration_client.post("/v1/store-search", json={"query": "sony"}, headers=headers).status_code == 503
    finally:
        app.dependency_overrides.pop(dependency)


@pytest.mark.asyncio
@pytest.mark.parametrize("query", ["ps5 standard", "ps5 slim estandar"])
async def test_la_edicion_estandar_tambien_busca_la_consola(factory, query):
    async with _catalog(factory) as source:
        await _add(factory, source, [
            *[(f"j{i}", f"Juego {i} Standard Edition PS5 Slim Estandar", "Sony", "Juegos", 20 + i) for i in range(14)],
            ("c", "Sony PlayStation 5 Slim Standard Estandar 1TB", "Sony", "Consolas", 549),
        ])
        result = await search_stores(query, _Nothing(), [source])
    assert result.offers[0][1].title.startswith("Sony PlayStation 5")


@pytest.mark.asyncio
@pytest.mark.parametrize(("query", "product"), [
    ("xiaomi 5000mah", "Xiaomi Redmi 13C 5000mAh 128GB"), ("lenovo thinkpad 65w", "Lenovo ThinkPad E14 65W"),
])
async def test_marca_y_potencia_no_traen_recambios(factory, query, product):
    async with _catalog(factory) as source:
        await _add(factory, source, [
            ("b", "Batería Xiaomi BN5A 5000mAh recambio", "OEM", "Recambios", 9),
            ("g", "Cargador Xiaomi 5000mAh", "Genérico", "", 7),
            ("m", "Xiaomi Redmi 13C 5000mAh 128GB", "Xiaomi", "Smartphones", 129),
            ("k", "Cargador Lenovo ThinkPad 65W", "Genérico", "", 15),
            ("l", "Lenovo ThinkPad E14 65W", "Lenovo", "Portátiles", 799),
        ])
        result = await search_stores(query, _Nothing(), [source])
    assert [offer.title for _, offer in result.offers] == [product]
