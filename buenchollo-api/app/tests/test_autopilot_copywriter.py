"""Textos de la IA: solo salen si se sostienen con la ficha de Amazon."""

import pytest

from app.modules.ai.domain.entities import COPY_FALLBACK_KEY
from app.modules.deal_autopilot.application.copywriter import AIUnavailable, CopyWriter, text_problem
from app.modules.deal_autopilot.domain.rules import Offer
from app.modules.deal_autopilot.domain.targets import BY_KEY
from app.modules.deal_autopilot.infrastructure.repository import CategoryNode

NODES = [
    CategoryNode("r1", "Informática", "informatica", None), CategoryNode("s1", "Monitores", "monitores", "r1"),
    CategoryNode("s2", "Teclados", "teclados", "r1"), CategoryNode("r2", "Audio", "audio", None),
    CategoryNode("s3", "Altavoces", "altavoces", "r2"), CategoryNode("r9", "Varios", "varios", None),
]
OFFER = Offer(asin="B0ABCDE123", raw_title="LG 27GS60F, monitor 27 pulgadas, 180 Hz", brand="LG",
              features=("Panel IPS de 27 pulgadas", "Tasa de refresco de 180 Hz y 1 ms", "Contraste 1.000:1"))
GOOD = {
    "telegram_text": "Monitor para jugar con imagen muy fluida gracias a sus 180 Hz.",
    "short_description": "Monitor gaming fluido de 180 Hz",
    "long_description": "**Monitor** pensado para jugar.\n• Panel IPS de 27 pulgadas con buen color\n• 180 Hz y 1 ms\n• Contraste 1000:1",
    "category_id": "r1", "subcategory_id": "s1",
}


class Enricher:
    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []

    def enrich_product(self, product, prompt, provider=None):
        self.calls.append((prompt, provider))
        return dict(self.answers.pop(0))


class Tagger:
    async def suggest_categories(self, title, description, available):
        return available[:2]


async def write(*answers):
    enricher = Enricher(*answers)
    writer = CopyWriter(enricher, Tagger(), ["#Monitores", "#Gaming", "#Otros"])
    return enricher, await writer.write(OFFER, "LG 27GS60F", BY_KEY["monitor-gaming"], NODES)


@pytest.mark.asyncio
async def test_textos_correctos():
    enricher, copy = await write(GOOD)
    assert copy["category_id"] == "r1" and copy["subcategory_id"] == "s1"
    assert copy["tags"] == ["#Monitores", "#Gaming"] and copy["title"] == "LG 27GS60F"
    prompt, provider = enricher.calls[0]
    assert provider == "openai" and "Varios" not in prompt


@pytest.mark.parametrize("text", [
    "Ahora por solo 99 €", "Con un gran descuento", "Una oferta única", "Hazte con el tuyo", "¡Cómpralo ya!",
    "Consíguelo en https://x.es", "Ahorra mucho", "Funciona a 240 Hz", "Pantalla de 32 pulgadas", "Un chollo",
])
def test_texto_prohibido_o_inventado(text):
    assert text_problem(text, OFFER.raw_title + "\n".join(OFFER.features))


@pytest.mark.asyncio
async def test_un_reintento_y_despues_se_descarta():
    bad = {**GOOD, "telegram_text": "Aprovecha este monitor de 240 Hz para jugar."}
    enricher, copy = await write(bad, GOOD)
    assert copy is not None and len(enricher.calls) == 2
    enricher, copy = await write(bad, bad)
    assert copy is None and len(enricher.calls) == 2


@pytest.mark.asyncio
async def test_de_la_ficha_larga_solo_se_quitan_las_lineas_dudosas():
    _, copy = await write({**GOOD, "long_description": GOOD["long_description"] + "\n• Batería de 5000 mAh"})
    assert "5000" not in copy["long"] and "180 Hz" in copy["long"]


@pytest.mark.asyncio
@pytest.mark.parametrize("ids,expected", [
    (("r1", "s2"), ("r1", "s2")), (("r2", "s1"), ("r1", "s1")), (("xx", "yy"), ("r1", "s1")),
    ((None, None), ("r1", "s1")), (("r9", None), ("r1", "s1")), (("r2", "s3"), ("r2", "s3")),
])
async def test_categoria_siempre_real_y_coherente(ids, expected):
    _, copy = await write({**GOOD, "category_id": ids[0], "subcategory_id": ids[1]})
    assert (copy["category_id"], copy["subcategory_id"]) == expected


@pytest.mark.asyncio
async def test_ia_caida_no_es_culpa_del_producto():
    with pytest.raises(AIUnavailable):
        await write({**GOOD, COPY_FALLBACK_KEY: True})


@pytest.mark.asyncio
async def test_a_un_chollo_que_vuelve_no_se_le_elige_categoria():
    """Ya tiene la suya (ADR-033)."""
    writer = CopyWriter(Enricher(GOOD), Tagger(), ["#Monitores", "#Gaming"])
    copy = await writer.write(OFFER, "El título del dueño", None, NODES)
    assert (copy["title"], copy["category_id"], copy["subcategory_id"]) == ("El título del dueño", None, None)
    assert copy["telegram"] and copy["tags"]
