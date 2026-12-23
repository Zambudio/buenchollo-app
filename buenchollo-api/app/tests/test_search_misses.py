"""Cuándo se registra una búsqueda sin resultado y qué texto se acepta."""

from unittest.mock import AsyncMock, Mock

import pytest

from app.core import events
from app.modules.analytics.application import search_misses
from app.modules.analytics.application.search_misses import RepeatFilter, storable_query
from app.modules.deals.application.search_deals import find_deals_page
from app.modules.deals.infrastructure.repository import DealRepository


@pytest.mark.parametrize(
    ("raw", "stored"),
    [
        ("  Steam  DECK ", "steam deck"),
        ("Portátil 16GB 512GB RTX 4070", "portatil 16gb 512gb rtx 4070"),
        ("batería 20.000 mAh", "bateria 20000 mah"),
        ("Galaxy S24 Ultra 256", "galaxy s24 ultra 256"),
        ("echo dot 5", "echo dot 5"),
        ("descuento 50% teclado", "descuento 50 teclado"),
        ("disco SSD M.2 2280 1TB", "disco ssd m 2 2280 1tb"),
    ],
)
def test_guarda_el_texto_normalizado(raw, stored):
    assert storable_query(raw) == stored


@pytest.mark.parametrize(
    "raw",
    [
        "ana.perez@example.com",
        "ana arroba example.com",
        "ana (at) example.com",
        "ana＠example.com",
        "612345678",
        "+34 612 34 56 78",
        "llamar 612-345-678",
        "612.345.678",
        "٦١٢٣٤٥٦٧٨",
        "612–345–678",
        "612—345—678",
        "612‑345‑678",
        "612_345_678",
        "612·345·678",
        "612:345:678",
        "612+345+678",
        "612+ 345+ 678",
        "612\u200b345\u200b678",
        "612\u00ad345\u00ad678",
        "612%2D345%2D678",
        "ana.perez%40gmail.com",
        "ana.perez%2540gmail.com",
        "ana&#64;example.com",
        "ana_arroba_gmail.com",
        "ana.perez gmail.com",
        "ana perez gmail com",
        "ana g\u200bmail com",
        "ana outlook.es",
        "12345678Z",
        "ES91 2100 0418 4502",
        "https://example.com/x",
        "www.example.com",
        "x",
        "%%%",
        "a" * 26,
        "palabra " * 9,
        "teclado " * 200,
    ],
)
def test_descarta_datos_personales_y_textos_raros(raw):
    assert storable_query(raw) is None


def test_la_misma_busqueda_seguida_cuenta_una_vez():
    now = [0.0]
    repeats = RepeatFilter(seconds=600, max_entries=2, clock=lambda: now[0])
    assert repeats.is_new("a")
    assert not repeats.is_new("a")
    assert repeats.is_new("b")
    now[0] = 601
    assert repeats.is_new("a")
    assert repeats.is_new("c")
    assert len(repeats) <= 2


@pytest.mark.asyncio
async def test_un_fallo_de_bd_no_sale_del_registro_ni_escribe_el_texto(monkeypatch, caplog):
    monkeypatch.setattr(search_misses, "_repeats", RepeatFilter())
    monkeypatch.setattr(search_misses, "_save", AsyncMock(side_effect=RuntimeError("relation does not exist: steam deck")))
    await search_misses.on_search_missed(events.SearchMissed(text="steam deck"))
    assert "No se pudo registrar" in caplog.text
    assert "steam deck" not in caplog.text


@pytest.mark.asyncio
async def test_lo_descartado_no_llega_a_la_bd(monkeypatch):
    save = AsyncMock()
    monkeypatch.setattr(search_misses, "_save", save)
    await search_misses.on_search_missed(events.SearchMissed(text="612345678"))
    save.assert_not_awaited()


def _empty_repo() -> Mock:
    repo = Mock(spec=DealRepository)
    repo.count_active = AsyncMock(return_value=0)
    repo.search_active = AsyncMock(return_value=[])
    repo.text_exists = AsyncMock(return_value=False)
    repo.visible_words = AsyncMock(return_value=set())
    return repo


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("filters", "page", "expected"),
    [
        ({"search": "steam deck", "include_expired": True}, 1, ["steam deck"]),
        ({"search": "steam deck"}, 2, []),
        ({"search": "steam deck", "min_price": 0}, 1, []),
        ({"search": "steam deck", "category_id": "c"}, 1, []),
        ({"search": None}, 1, []),
        ({"search": "   "}, 1, []),
    ],
)
async def test_solo_cuenta_la_primera_pagina_sin_filtros(filters, page, expected):
    missed = []
    await find_deals_page(_empty_repo(), missed.append, filters, sort="recent", page=page, page_size=12)
    assert missed == expected
