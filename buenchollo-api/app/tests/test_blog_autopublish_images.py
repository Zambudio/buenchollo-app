"""Fotos de producto del publicador: mismo lienzo para todas."""

import io

import pytest
from PIL import Image

from app.modules.blog_autopublish.infrastructure.image_tools import (
    PRODUCT_CANVAS,
    PRODUCT_PADDING,
    ImageProcessingError,
    product_canvas,
)


def _cutout(size: tuple[int, int], box: tuple[int, int, int, int]) -> bytes:
    image = Image.new("RGBA", size, (0, 0, 0, 0))
    image.paste((200, 30, 30, 255), box)
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


@pytest.mark.parametrize(
    ("size", "box"),
    [
        ((260, 260), (40, 10, 220, 250)),  # foto pequeña y vertical
        ((1500, 900), (100, 300, 1400, 700)),  # foto grande y apaisada
    ],
)
def test_todas_las_fotos_salen_en_el_mismo_lienzo_centradas(size, box):
    result = Image.open(io.BytesIO(product_canvas(_cutout(size, box))))
    assert result.size == (PRODUCT_CANVAS, PRODUCT_CANVAS)
    assert result.mode == "RGBA"
    left, top, right, bottom = result.getchannel("A").getbbox()
    # El lado largo ocupa el lienzo menos el margen; el corto queda centrado.
    assert max(right - left, bottom - top) == PRODUCT_CANVAS - 2 * PRODUCT_PADDING
    assert abs(left - (PRODUCT_CANVAS - right)) <= 1
    assert abs(top - (PRODUCT_CANVAS - bottom)) <= 1


def test_recorte_vacio_o_diminuto_falla():
    with pytest.raises(ImageProcessingError):
        product_canvas(_cutout((200, 200), (0, 0, 0, 0)))
    with pytest.raises(ImageProcessingError):
        product_canvas(_cutout((400, 400), (0, 0, 20, 20)))
