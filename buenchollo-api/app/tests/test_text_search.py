"""Regla de texto del buscador (dominio puro). La coincidencia real contra
PostgreSQL está en test_text_search_integration.py."""

import importlib.util
from pathlib import Path

import pytest

from app.core.text import ACCENTED, PLAIN, normalize
from app.modules.deals.domain.models import Deal
from app.modules.deals.domain.text_search import suggest_corrections, term_patterns


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("  Portátil  ÁÉÍÓÚ ñ Ç ", "portatil aeiou n c"),
        ("Port\u0061\u0301til", "portatil"),
        ("WH-1000XM5", "wh 1000xm5"),
        ("10,9 pulgadas", "10.9 pulgadas"),
        ("20.000 mAh", "20000 mah"),
        ("Galaxy S24+", "galaxy s24 plus"),
        ("8GB+128GB", "8gb 128gb"),
        ("fin. de v2.", "fin de v2"),
        ("100% _ \\ ' \x00", "100"),
        ("Привет", ""),
    ],
)
def test_normaliza(raw, expected):
    assert normalize(raw) == expected


def test_cada_letra_con_signo_tiene_equivalente():
    assert len(ACCENTED) == len(PLAIN)


def test_la_migracion_calcula_la_misma_columna_que_el_modelo():
    """Si falla: la regla de `normalize` ha cambiado y hace falta otra migración."""
    path = Path(__file__).parents[2] / "alembic/versions/20261222180000_tolerant_search.py"
    spec = importlib.util.spec_from_file_location("tolerant_search", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    assert str(Deal.__table__.c.search_text.computed.sqltext) == migration.SEARCH_TEXT_SQL


def test_ignora_palabras_vacias_salvo_que_no_haya_otras():
    assert len(term_patterns("auriculares de Sony para el móvil")) == 3
    assert len(term_patterns("para")) == 1


def test_sin_nada_buscable_no_hay_terminos():
    assert term_patterns("%%%") == []


def test_un_titulo_largo_no_se_corta_a_media_palabra():
    title = "auriculares " * 8 + "wh1000xm5"  # el límite de 100 cae dentro del modelo
    assert term_patterns(title) == term_patterns("auriculares " * 8)


def test_demasiadas_palabras_desconocidas_no_se_corrigen():
    """La comparación con el catálogo es CPU del proceso entero: se acota."""
    assert len(suggest_corrections("airpds sonny xaomi", CATALOG)) == 3
    assert suggest_corrections("airpds sonny xaomi smasung", CATALOG) == {}


def test_texto_enorme_se_acota():
    assert len(term_patterns("ab " * 5000)) <= 12


CATALOG = {"airpods", "apple", "sony", "samsung", "xiaomi", "auriculares", "macbook", "ultra", "stream"}


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("airpds pro", {"airpds": ["airpods"]}),
        ("airpdos", {"airpdos": ["airpods"]}),
        ("Xaomi", {"xaomi": ["xiaomi"]}),
        ("sonny", {"sonny": ["sony"]}),
        ("smasung", {"smasung": ["samsung"]}),
        ("auricualres", {"auricualres": ["auriculares"]}),
        ("aurriculaes", {"aurriculaes": ["auriculares"]}),
    ],
)
def test_corrige_erratas_con_palabras_del_catalogo(query, expected):
    assert suggest_corrections(query, CATALOG) == expected


@pytest.mark.parametrize(
    "query",
    [
        "macbook",  # existe: no se toca
        "sonu",  # corta: demasiadas palabras a un error de distancia
        "s25",
        "iphone15",
        "nintendo",
    ],
)
def test_no_corrige_lo_que_no_debe(query):
    assert suggest_corrections(query, CATALOG | {"s24", "iphone14"}) == {}
