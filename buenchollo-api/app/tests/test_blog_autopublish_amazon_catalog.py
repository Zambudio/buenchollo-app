"""Búsqueda en Amazon del publicador: solo aparatos, no libros sobre ellos."""

from types import SimpleNamespace

import pytest

from app.modules.blog_autopublish.domain.matching import best_candidates, exact_name_match
from app.modules.blog_autopublish.infrastructure import amazon_catalog
from app.modules.blog_autopublish.infrastructure.amazon_catalog import AmazonCatalog


def _item(asin, title, group):
    info = {"title": {"displayValue": title}}
    if group:
        info["classifications"] = {"productGroup": {"displayValue": group}}
    return {"asin": asin, "itemInfo": info}


# Títulos y grupos reales de amazon.es al buscar «DWARF 3» (2026-12-22).
TELESCOPE = _item("B0FHP6K4BK", "DWARFLAB Telescopio inteligente Dwarf 3 - Portátil, captura astronomía", "Cámara")
BOOKS = [
    _item("B0HBSRBHH2", "DWARF 3 GUÍA DE USUARIO 2026-2027: Configuración Completa, Astrofotografía", "Libro"),
    _item("B0GGHD1F97", "DWARF 3 TELESCOPIO INTELIGENTE GUÍA DEL USUARIO: El manual definitivo", "Libro"),
]


def _search(monkeypatch, items):
    sent = {}

    def post(url, json, headers, timeout):
        sent.update(json)
        return SimpleNamespace(status_code=200, json=lambda: {"searchResult": {"items": items}})

    monkeypatch.setattr(amazon_catalog.requests, "post", post)
    monkeypatch.setattr(amazon_catalog, "_MIN_INTERVAL", 0)
    catalog = AmazonCatalog.__new__(AmazonCatalog)
    catalog._settings = SimpleNamespace(amazon_affiliate_tag="test-21", amazon_pace_enabled=False)
    catalog._client = SimpleNamespace(_get_token=lambda: "test")
    catalog._last_call = 0.0
    return catalog.search("DWARF 3"), sent


def test_una_guia_de_usuario_no_gana_al_telescopio(monkeypatch):
    found, sent = _search(monkeypatch, [*BOOKS, TELESCOPE])
    assert [c.asin for c in found] == ["B0FHP6K4BK"]
    assert "itemInfo.classifications" in sent["resources"], "sin pedirlo, Amazon no manda el grupo"
    titles = [c.title for c in found]
    assert best_candidates("DWARF 3", titles) == [0]
    assert exact_name_match("DWARF 3", titles) is None, "lo confirma la IA"


@pytest.mark.parametrize(
    "group",
    ["Compra de libro digital", "Audible", "Música", "DVD", "Vídeo bajo demanda", "Software", "Software digital", "Tarjeta regalo"],
)
def test_tampoco_otros_contenidos(monkeypatch, group):
    assert _search(monkeypatch, [_item("B0", "DWARF 3", group)])[0] == []


@pytest.mark.parametrize(
    ("title", "group"),
    [
        ("Kindle Paperwhite", "Texto digital"),
        ("RAY-BAN Meta Gen 2 Wayfarer - Gafas IA", "Videojuegos"),
        ("Brother P700 P-Touch - Etiquetadora", "Material de oficina"),
        ("Aparato sin grupo", None),
    ],
)
def test_los_aparatos_con_grupos_raros_o_sin_grupo_se_quedan(monkeypatch, title, group):
    assert [c.title for c in _search(monkeypatch, [_item("B0", title, group)])[0]] == [title]
