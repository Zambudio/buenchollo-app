"""Buscador y registro de búsquedas sin resultado contra PostgreSQL real
(transacción revertida)."""

import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
import pytest_asyncio
from sqlalchemy import inspect, select, update
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.core.config import get_settings
from app.core.text import normalize
from app.modules.analytics.domain.models import SearchMiss
from app.modules.analytics.infrastructure.repository import AnalyticsRepository
from app.modules.analytics.infrastructure.search_misses import MAX_TEXTS_PER_DAY, SearchMissRepository
from app.modules.deals.api.schemas import DealCardResponse
from app.modules.deals.application.search_deals import find_deals, find_deals_page
from app.modules.deals.domain.models import Deal
from app.modules.deals.infrastructure.repository import DealRepository

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


@pytest_asyncio.fixture
async def session():
    engine = create_async_engine(get_settings().database_url, connect_args={"statement_cache_size": 0})
    conn = await engine.connect()
    trans = await conn.begin()
    try:
        session = AsyncSession(bind=conn, expire_on_commit=False)
        # La BD local puede traer catálogo: aquí solo cuentan las fichas del test.
        await session.execute(update(Deal).values(status="draft"))
        yield session
    finally:
        await trans.rollback()
        await conn.close()
        await engine.dispose()


async def _add(session, title: str, *, status="active", price=50.0, brand=None, hours_ago=0) -> Deal:
    deal = Deal(
        title=title,
        slug=f"buscador-{uuid.uuid4().hex}",
        current_price=price,
        brand=brand,
        affiliate_url="https://www.amazon.es/dp/B000000000?tag=x",
        status=status,
        published_at=datetime.now(timezone.utc) - timedelta(hours=hours_ago),
        images=[],
    )
    session.add(deal)
    await session.flush()
    return deal


async def _titles(session, query: str, **kwargs) -> list[str]:
    return [d.title for d in await find_deals(DealRepository(session), search=query, **kwargs)]


@pytest.mark.parametrize(
    ("title", "query"),
    [
        ("Apple AirPods Pro (2.ª generación)", "airpods pro apple"),
        ("Apple AirPods Pro", "AIRPODS"),
        ("Apple AirPods Pro", "air pods"),
        ("Portátil Gaming MSI", "portatil gaming"),
        ("Raton Logitech MX", "ratón"),
        ("Auriculares Sony WH-1000XM5 Negro", "sony wh1000xm5"),
        ("Auriculares Sony WH-1000XM5 Negro", "sony wh 1000 xm5"),
        ("Auriculares Sony WH-1000XM5 Negro", "xm5"),
        ("Portátil HP 16GB RAM 512 GB SSD", "hp 16 gb 512gb"),
        ("iPhone 15 128GB", "iphone 15 128"),
        ("iPhone 15 128GB", "iphone15"),
        ("iPhone 15 128GB", "phone"),
        ("Consola PS5 Slim", "ps 5"),
        ("Consola PS 5 Slim", "ps5"),
        ("Samsung Galaxy S24+ 256 GB", "s24 plus"),
        ("Samsung Galaxy S24 Ultra", "galaxy s 24"),
        ("iPad 10,9 pulgadas", "ipad 10.9"),
        ("Batería 20.000 mAh", "bateria 20000mah"),
        ("Cargador USB-C 65W", "cargador usb c 65 w"),
        ("Cargador USB-C 65W", "cargador 65"),
        ("Cargador USB-C 65W", "cargador para usb-c de 65w"),
        ("Monitor 27\" QHD", "monitor 27 pulgadas"),
        ("Cargador USB-C de 68 W", "68 W"),
        ("Cargador USB-C de 68 W", "68w"),
        ("Cargador USB-C de 100 W", "cargador 100w"),
        ("Televisor 8 K", "televisor 8k"),
        ("Memoria 8 G", "memoria 8g"),
        ("Samsung Monitor Odyssey G3 G30H", "odyssey g3"),
        ("Samsung Monitor Odyssey G5 G50D", "odyssey g5"),
        ("Gráfica MSI RTX5070", "msi 5070"),
        ("Apple AirPods Pro", "airpds pro"),
        ("Auriculares Xiaomi Redmi Buds", "auricualres xaomi"),
    ],
)
async def test_encuentra(session, title, query):
    await _add(session, title)
    await _add(session, "Cafetera de goteo")
    assert await _titles(session, query) == [title]


@pytest.mark.parametrize(
    ("title", "query"),
    [
        ("Portátil HP 16 GB RAM", "portatil 8 gb"),
        ("Portátil HP 16 GB RAM", "portatil 6gb"),
        ("Móvil 128GB", "movil 8gb"),
        ("Samsung Galaxy S25", "galaxy s24"),
        ("Samsung Galaxy S240", "galaxy s24"),
        ("Samsung Galaxy S25", "galxy s24"),
        ("Apple iPhone 15 16GB", "iphone 16"),
        ("Apple iPhone 15 16 GB", "iphone 16"),
        ("Apple iPhone 15 Pro chip A17", "iphone 17"),
        ("Apple iPhone 16e", "iphone 16"),
        ("Redmi Note 13 5G", "redmi note 5"),
        ("Redmi Note 13 5 G", "redmi note 5"),
        ("Cargador USB-C de 168 W", "68w"),
        ("Portátil HP 16 G", "hp 16"),
        ("iPad 10,9 pulgadas", "ipad 9"),
        ("iPad 10,9 pulgadas", "ipad 10"),
        ("MacBook Air con procesador M3", "macbook pro"),
        ("Funda iPad de aluminio", "ipad mini"),
        ("Cable 10m 3 unidades", "m3"),
        ("Samsung Galaxy S24", "samsung galaxy s24 plus"),
        ("Apple AirPods Pro", "%"),
        ("Apple AirPods Pro", "airpods_pro_max"),
        ("Apple AirPods Pro", "airpods sony"),
    ],
)
async def test_no_mezcla_modelos_ni_inventa(session, title, query):
    await _add(session, title)
    assert await _titles(session, query) == []


@pytest.mark.parametrize(
    "title",
    ["  Portátil ÑANDÚ (2.ª gen.) 10,9\" ", "S24+ 8GB+128GB", "20.000 mAh, v2. y .5", "Port\u0061\u0301til Øre — ®", "ÁÀÄÂÃÅ"],
)
async def test_sql_y_python_normalizan_igual(session, title):
    deal = await _add(session, title)
    stored = (await session.execute(select(Deal.search_text).where(Deal.id == deal.id))).scalar_one()
    assert stored == normalize(title)
    deal.brand = "Señor Tés"
    await session.flush()
    stored = (await session.execute(select(Deal.search_text).where(Deal.id == deal.id))).scalar_one()
    assert stored == normalize(f"{title} señor tés")


async def test_la_marca_tambien_cuenta(session):
    await _add(session, "AirPods Pro 2", brand="Apple")
    assert await _titles(session, "apple airpods") == ["AirPods Pro 2"]


async def test_con_resultados_exactos_no_se_mezclan_aproximados(session):
    await _add(session, "Tablet Lenovo", hours_ago=5)
    await _add(session, "Tableta gráfica Wacom")
    await _add(session, "Tablon de madera")
    assert await _titles(session, "tablet") == ["Tableta gráfica Wacom", "Tablet Lenovo"]


async def test_un_filtro_sin_resultados_no_se_rellena_con_otro_producto(session):
    await _add(session, "Consola Stream Deck", price=20)
    await _add(session, "Consola Steam Deck", price=400)
    assert await _titles(session, "steam deck", max_price=50) == []
    missed = []
    page = await find_deals_page(
        DealRepository(session), missed.append, {"search": "steam deck", "max_price": 50}, sort="recent", page=1, page_size=10
    )
    assert (page.total, missed) == (0, [])


async def test_los_borradores_no_salen_ni_sirven_para_corregir(session):
    await _add(session, "Apple AirPods Pro", status="draft")
    assert await _titles(session, "airpods") == []
    assert await _titles(session, "airpds") == []


async def test_sin_oferta_detras_de_las_vigentes_y_orden_elegido(session):
    await _add(session, "Robot aspirador A", status="expired", price=1)
    await _add(session, "Robot aspirador B", price=90)
    await _add(session, "Aspirador robot C", price=40, hours_ago=3)
    for query in ("aspirador robot", "aspirdor robot"):
        assert await _titles(session, query, include_expired=True, sort="price_asc") == [
            "Aspirador robot C",
            "Robot aspirador B",
            "Robot aspirador A",
        ]
        assert await _titles(session, query, sort="recent") == ["Robot aspirador B", "Aspirador robot C"]


@pytest.mark.parametrize("query", ["teclado mecanico", "tecaldo mecanico"])
async def test_paginacion_estable_y_total_coherente(session, query):
    for _ in range(25):
        await _add(session, "Teclado mecánico RGB", price=30)
    seen = []
    for number in (1, 2, 3):
        page = await find_deals_page(
            DealRepository(session), None, {"search": query}, sort="popular", page=number, page_size=10
        )
        assert (page.total, page.page, page.total_pages) == (25, number, 3)
        seen += [d.id for d in page.items]
    assert len(set(seen)) == 25


# ── Búsquedas sin resultado ──────────────────────────────────────────────────


async def test_registra_texto_dia_y_contador(session):
    repo = SearchMissRepository(session)
    today = date(2026, 12, 22)
    await repo.add("steam deck", today)
    await repo.add("steam deck", today)
    await repo.add("steam deck", today + timedelta(days=1))
    rows = (await session.execute(select(SearchMiss.search_date, SearchMiss.query, SearchMiss.times))).all()
    assert sorted(tuple(r) for r in rows if r.query == "steam deck") == [
        (today, "steam deck", 2),
        (today + timedelta(days=1), "steam deck", 1),
    ]
    assert set(SearchMiss.__table__.columns.keys()) == {"search_date", "query", "times"}


async def test_limite_diario_de_textos_distintos(session):
    repo = SearchMissRepository(session)
    day = date(2001, 1, 1)
    session.add_all(SearchMiss(search_date=day, query=f"texto {n}", times=1) for n in range(MAX_TEXTS_PER_DAY))
    await session.flush()
    await repo.add("uno de mas", day)
    await repo.add("texto 0", day)
    rows = dict((await session.execute(select(SearchMiss.query, SearchMiss.times).where(SearchMiss.search_date == day))).all())
    assert len(rows) == MAX_TEXTS_PER_DAY
    assert rows["texto 0"] == 2


async def test_la_limpieza_de_analitica_borra_a_los_90_dias(session):
    today = datetime.now(timezone.utc).date()
    for days in (0, 89, 91):
        session.add(SearchMiss(search_date=today - timedelta(days=days), query="retencion", times=1))
    await session.flush()
    await AnalyticsRepository(session).delete_expired(25)
    left = (await session.execute(select(SearchMiss.search_date).where(SearchMiss.query == "retencion"))).scalars().all()
    assert sorted(left) == [today - timedelta(days=89), today]


async def test_search_text_no_viaja_con_el_chollo(session):
    await _add(session, "Impresora 3D")
    session.expunge_all()
    [deal] = await DealRepository(session).search_active(search="impresora 3d")
    assert "search_text" not in deal.__dict__


async def test_los_listados_no_traen_los_textos_largos(session):
    """La tarjeta no los enseña y gastan transferencia de Supabase (ADR-028)."""
    deal = await _add(session, "Altavoz de prueba")
    deal.description, deal.telegram_text = "Descripción larga", "Post largo"
    await session.flush()
    session.expunge_all()
    repo = DealRepository(session)
    long_texts = {"description", "telegram_text", "import_snapshot"}
    for found in (await repo.search_active(include_expired=True), await repo.get_latest_active(),
                  await repo.get_popular_active()):
        [card] = found
        assert long_texts <= inspect(card).unloaded
        assert DealCardResponse.model_validate(card).title == "Altavoz de prueba"
        session.expunge_all()
    assert (await repo.get_by_id(deal.id)).description == "Descripción larga"
