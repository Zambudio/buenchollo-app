from decimal import Decimal

import pytest

from app.modules.store_search.application.search import search_stores
from app.modules.store_search.domain.click_token import sign, verify
from app.modules.store_search.domain.ports import StoreOffer, StoreResult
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


@pytest.mark.asyncio
async def test_se_ordena_por_lo_que_se_paga_con_el_envio_y_una_tienda_caida_no_afecta():
    class Shop:
        def __init__(self, name, *offers):
            self.key = self.name = name
            self.offers = [StoreOffer(name, "https://x", Decimal(p), shipping=s) for p, s in offers]

        async def search(self, query):
            if not self.offers:
                raise RuntimeError("caída")
            return StoreResult(self.key, self.name, "ok", None, self.offers)

    result = await search_stores("x", Shop("amazon"), [
        Shop("aparte", ("98", Decimal("3.94"))), Shop("gratis", ("100", Decimal(0))), Shop("no lo dice", ("99", None)), Shop("rota"),
    ])
    assert [store.name for store, _ in result.offers] == ["no lo dice", "gratis", "aparte"]
    assert [store.status for store in result.stores] == ["ok", "ok", "ok", "unavailable"]
