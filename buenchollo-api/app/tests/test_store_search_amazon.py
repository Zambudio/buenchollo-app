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
