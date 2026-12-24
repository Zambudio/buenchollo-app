"""Respuesta real de la Creators API (2026-12-23) y llamada del buscador."""

from decimal import Decimal
from unittest.mock import MagicMock, patch

import importlib.util
from pathlib import Path

import pytest

from app.core.config import Settings
from app.modules.affiliates.domain.models import AffiliateFeedProduct
from app.modules.products.application.preview_product_from_url import ProductProviderBusyError
from app.modules.products.infrastructure import amazon_pace
from app.modules.store_search.application.amazon_source import select_offers
from app.modules.store_search.infrastructure import amazon_client
from app.modules.store_search.infrastructure.amazon_client import AmazonSearchClient, parse_item


def _listing(condition, amount, kind="IN_STOCK"):
    return {
        "condition": {"value": condition}, "availability": {"type": kind},
        "price": {"money": {"amount": amount, "currency": "EUR"}},
    }


def _item(asin="B0BXM22X99", title="Sony WH-1000XM5 Auriculares inalámbricos | Azul", listings=(), group="Electrónica"):
    return {
        "asin": asin,
        "detailPageURL": f"https://www.amazon.es/dp/{asin}?tag=otro-21&linkCode=osi&th=1&psc=1",
        "itemInfo": {
            "title": {"displayValue": title}, "byLineInfo": {"brand": {"displayValue": "Sony"}},
            "classifications": {"productGroup": {"displayValue": group}},
        },
        "images": {"primary": {"medium": {"url": "https://m.media-amazon.com/images/I/21m0YJkUsyL._SL160_.jpg"}}},
        "offersV2": {"listings": list(listings)},
    }


def test_precio_nuevo_y_usado_mas_bajos_con_nuestro_tag():
    _, offer = parse_item(
        _item(listings=[_listing("New", 230), _listing("New", 227.0), _listing("Used", 197.68, "IN_STOCK_SCARCE"),
                        _listing("New", 99, "OUT_OF_STOCK")]), "nuestro-21")
    assert (offer.price, offer.used_price) == (Decimal("227.0"), Decimal("197.68"))
    assert offer.url == "https://www.amazon.es/dp/B0BXM22X99?linkCode=osi&th=1&psc=1&tag=nuestro-21"


def test_solo_usado_no_se_ensena_como_nuevo():
    _, offer = parse_item(_item(listings=[_listing("Used", 174.45)]), "x-21")
    assert (offer.price, offer.used_price) == (None, Decimal("174.45"))


@pytest.mark.parametrize("item", [
    _item(), _item(listings=[_listing("New", 12)], group="Libro"), {"asin": "B0BXM22X99"},
])
def test_sin_precio_o_no_es_un_aparato_se_descarta(item):
    assert parse_item(item, "x-21") is None


def test_colores_con_el_mismo_titulo_una_sola_vez_y_sin_otros_modelos():
    found = [parse_item(_item(asin, title, [_listing("New", price)]), "x-21") for asin, title, price in [
        ("B000000001", "Sony WH-1000XM5 Auriculares", 227), ("B000000002", "Sony WH-1000XM5 Auriculares", 219),
        ("B000000003", "Sony WH-1000XM6 Auriculares", 349), ("B000000004", "Funda para Sony WH-1000XM5", 12),
    ]]
    assert [o.price for o in select_offers("sony wh 1000xm5", found)] == [Decimal("219")]


REFURBISHED = "Apple iPhone 13, 128GB, Medianoche (Reacondicionado)"


@pytest.mark.parametrize("title", [
    REFURBISHED, "Apple iPhone 13 128GB (Renewed)", "Apple iPhone 13 128GB Refurbished", "iPhone 13 reacondicionada",
    "Apple iPhone 13 128GB recondicionado", "Apple iPhone 13 Seminuevo", "Apple iPhone 13 de segunda mano",
])
def test_regresion_un_reacondicionado_no_es_nuevo_aunque_amazon_lo_diga(title):
    """Caso real B0BBPGSSFZ (2026-12-23): `condition.value` llega como «New»."""
    _, offer = parse_item(_item(title=title, listings=[_listing("New", 267.29), _listing("Used", 250)]), "x-21")
    assert (offer.refurbished, offer.price, offer.used_price) == (True, Decimal("250"), None)


@pytest.mark.parametrize("title", [
    "Apple iPhone 13 128GB nuevo, no reacondicionado", "Apple iPhone 13 128GB (no es reacondicionado)",
])
def test_no_reacondicionado_es_nuevo(title):
    _, offer = parse_item(_item(title=title, listings=[_listing("New", 700), _listing("Used", 450)]), "x-21")
    assert (offer.refurbished, offer.price, offer.used_price) == (False, Decimal("700"), Decimal("450"))


def test_una_oferta_reacondicionada_de_un_producto_nuevo_no_baja_el_precio_nuevo():
    listing = _listing("New", 150)
    listing["condition"]["subCondition"] = "Refurbished"
    _, offer = parse_item(_item(listings=[_listing("New", 227), listing]), "x-21")
    assert (offer.refurbished, offer.price, offer.used_price) == (False, Decimal("227"), Decimal("150"))


def test_el_reacondicionado_no_sustituye_al_nuevo_del_mismo_modelo():
    found = [parse_item(_item(asin, title, [_listing("New", price)]), "x-21") for asin, title, price in [
        ("B000000001", "Apple iPhone 13 128GB", 499), ("B000000002", "Apple iPhone 13 128GB (Reacondicionado)", 267),
    ]]
    assert [(o.price, o.refurbished) for o in select_offers("iphone 13", found)] == [
        (Decimal("499"), False), (Decimal("267"), True),
    ]


def test_al_unir_colores_no_se_pierde_el_usado_mas_barato():
    found = [parse_item(_item(asin, title, listings), "x-21") for asin, title, listings in [
        ("B000000001", "Sony WH-1000XM5 Auriculares Negro", [_listing("New", 219), _listing("Used", 190)]),
        ("B000000002", "Sony WH-1000XM5 Auriculares Azul", [_listing("New", 227), _listing("Used", 150)]),
    ]]
    offers = select_offers("sony wh 1000xm5", found)
    assert [(o.price, o.used_price) for o in offers] == [(Decimal("219"), Decimal("190")), (None, Decimal("150"))]
    assert "B000000002" in offers[1].url


def test_la_consola_va_antes_que_sus_juegos_y_mandos():
    found = [parse_item(_item(asin, title, [_listing("New", price)]), "x-21") for asin, title, price in [
        ("B000000001", "Marvel's Spider-Man 2 PS5", 49), ("B000000002", "Mando DualSense PS5 Blanco", 69),
        ("B000000003", "Sony PlayStation®5 Slim - Consola con lector", 499),
        ("B000000004", "PlayStation 5 Pro - Consola 2TB", 799),
    ]]
    assert [o.price for o in select_offers("ps5", found)] == [Decimal("499"), Decimal("49"), Decimal("69")]


GAMES = [
    *[(f"B00000000{i}", f"PlayStation 5 Slim + God of War Ragnarok Lote {i}", 499 + i) for i in range(7)],
    ("B000000009", "God of War Ragnarok PS5", 39),
]


def test_quien_busca_un_juego_lo_ve_aunque_haya_muchos_lotes_de_consola():
    found = [parse_item(_item(asin, title, [_listing("New", price)]), "x-21") for asin, title, price in reversed(GAMES)]
    assert select_offers("god of war ps5", found)[0].price == Decimal("39")


def test_mando_ps5_en_el_orden_de_amazon():
    found = [parse_item(_item(asin, title, [_listing("New", price)]), "x-21") for asin, title, price in [
        ("B000000001", "Mando DualSense PS5 Blanco", 69), ("B000000002", "PlayStation 5 Slim + Mando PS5 extra", 549),
    ]]
    assert [o.price for o in select_offers("mando ps5", found)] == [Decimal("69"), Decimal("549")]


def _client():
    client = AmazonSearchClient(Settings(amazon_client_id="i", amazon_client_secret="s", amazon_affiliate_tag="x-21"))
    client._get_token = lambda: "t"
    return client


@pytest.mark.parametrize(("status", "limited"), [(429, True), (500, False), (403, False)])
def test_errores_de_amazon(status, limited):
    with patch.object(amazon_client.requests, "post", return_value=MagicMock(status_code=status)):
        with pytest.raises(ProductProviderBusyError) as error:
            _client().search("sony")
    assert error.value.rate_limited is limited


def test_404_es_una_busqueda_sin_resultados():
    with patch.object(amazon_client.requests, "post", return_value=MagicMock(status_code=404)):
        assert _client().search("zzz") == []


def test_si_falla_la_base_de_datos_la_publicacion_sigue_y_no_insiste(monkeypatch):
    connect = MagicMock(side_effect=OSError("sin red"))
    monkeypatch.setattr(amazon_pace.psycopg2, "connect", connect)
    monkeypatch.setattr(amazon_pace, "_disabled_until", 0.0)
    settings = Settings(database_url="postgresql+asyncpg://x", amazon_pace_enabled=True)
    amazon_pace.wait_for_amazon_turn(settings)
    amazon_pace.wait_for_amazon_turn(settings)
    connect.assert_called_once()


def test_espera_el_turno_que_le_dan(monkeypatch):
    sleep = MagicMock()
    monkeypatch.setattr(amazon_pace, "_disabled_until", 0.0)
    monkeypatch.setattr(amazon_pace, "_take_turn", lambda url: 0.8)
    monkeypatch.setattr(amazon_pace.time, "sleep", sleep)
    amazon_pace.wait_for_amazon_turn(Settings(database_url="postgresql+asyncpg://x", amazon_pace_enabled=True))
    sleep.assert_called_once_with(0.8)


def test_la_migracion_calcula_la_misma_columna_que_el_modelo():
    path = Path(__file__).parents[2] / "alembic/versions/20261223150000_store_search.py"
    spec = importlib.util.spec_from_file_location("store_search_migration", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    assert str(AffiliateFeedProduct.__table__.c.search_text.computed.sqltext) == migration.SEARCH_TEXT_SQL
