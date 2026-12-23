import pytest

from app.modules.store_search.domain.click_token import sign, verify
from app.modules.store_search.domain.query import InvalidSearchError, clean_query


def test_normaliza_para_que_dos_textos_iguales_compartan_cache():
    assert clean_query("  Auriculares   SONY ") == clean_query("auriculares sony") == "auriculares sony"


@pytest.mark.parametrize("raw", ["", " ", "a", "%%%", "de la", "x" * 101, " ".join(["tv"] * 13),
                                 "pepe@gmail.com", "pepe%40gmail.com", "llama al 612 345 678", "https://malo.com/x"])
def test_rechaza_lo_que_no_es_una_busqueda(raw):
    with pytest.raises(InvalidSearchError):
        clean_query(raw)


@pytest.mark.parametrize("raw", ["ps5", "tv", "rtx 5070 12gb 32gb 1tb", "Sony WH-1000XM5 auriculares con cancelación de ruido negro"])
def test_acepta_busquedas_normales(raw):
    assert clean_query(raw)


def test_solo_vale_el_enlace_firmado_para_esa_tienda():
    from datetime import date, timedelta

    day, url = date(2026, 12, 23), "https://www.amazon.es/dp/B0?tag=x"
    token = sign("s3cr3t", "amazon", url, day)
    assert verify("s3cr3t", "amazon", url, token, day)
    assert verify("s3cr3t", "amazon", url, token, day + timedelta(days=1))
    assert not verify("s3cr3t", "amazon", url, token, day + timedelta(days=2))
    assert not verify("s3cr3t", "coolmod", url, token, day)
    assert not verify("s3cr3t", "amazon", "https://malo.com", token, day)
    assert not verify("otro", "amazon", url, token, day)
    assert not verify("s3cr3t", "amazon", url, "ñ", day)
