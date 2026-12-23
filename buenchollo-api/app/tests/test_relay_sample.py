"""El chollo de la comprobación previa sale del mismo camino que uno de verdad (ADR-031)."""

import asyncio
import base64
import io

from PIL import Image

from scripts.relay_sample import CHANNEL, relay_body

DEAL = {
    "id": "d1", "title": "Teclado", "short_description": "Mecánico", "current_price": 20.0, "previous_price": 40.0,
    "discount_percentage": 50, "affiliate_url": "https://amzn.to/x", "image_url": "https://example.com/a.jpg",
    "store": {"name": "Amazon"},
}


def _photo(url, deadline=None):
    out = io.BytesIO()
    Image.new("RGB", (400, 400), "navy").save(out, "JPEG")
    return out.getvalue()


def test_has_icons_link_bold_and_the_card():
    body = asyncio.run(relay_body(DEAL, _photo))
    assert set(body) == {"clave", "canal", "texto", "entidades", "foto", "caduca"} and body["canal"] == CHANNEL
    kinds = [entity["type"] for entity in body["entidades"]]
    assert kinds.count("custom_emoji") == 4 and {"text_link", "bold"} <= set(kinds)
    card = Image.open(io.BytesIO(base64.b64decode(body["foto"])))
    assert card.format == "JPEG" and card.size != (400, 400)
    assert "💶" not in body["texto"] and "https://amzn.to/x" in body["texto"]
