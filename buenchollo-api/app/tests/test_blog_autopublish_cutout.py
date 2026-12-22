"""El recorte de las fotos de producto no pierde partes del producto.

Las fotos son sintéticas pero con los tonos medidos en las reales: fondo 255 y,
en el QNAP TS-233, una carcasa de 248 a 254 a la que isnet da máscara 0."""

import io

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFilter

from app.modules.blog_autopublish.infrastructure import cutout
from app.modules.blog_autopublish.infrastructure.cutout import MAIN_MODEL, SECOND_MODEL, Method, cut_out

SIZE = 400


def _photo(*shapes, background=255) -> Image.Image:
    image = Image.new("RGB", (SIZE, SIZE), (background,) * 3)
    draw = ImageDraw.Draw(image)
    for box, colour in shapes:
        draw.rectangle(box, fill=colour)
    return image


def _mask(*boxes, value=255) -> Image.Image:
    mask = Image.new("L", (SIZE, SIZE), 0)
    for box in boxes:
        ImageDraw.Draw(mask).rectangle(box, fill=value)
    return mask


def _bytes(image: Image.Image) -> bytes:
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


class Models:
    """isnet (foto normal), u2net e isnet con los blancos oscurecidos."""

    def __init__(self, main, second=None, boosted=None):
        self.masks = {MAIN_MODEL: [main, boosted or main], SECOND_MODEL: [second or main]}
        self.calls = []

    def __call__(self, photo: bytes, model: str) -> bytes:
        self.calls.append(model)
        return _bytes(self.masks[model].pop(0))


def _alpha(result) -> np.ndarray:
    return np.asarray(result.image.getchannel("A"))


STRIP, BODY = (100, 60, 130, 340), (131, 60, 300, 340)


def _white_nas() -> Image.Image:
    image = _photo((STRIP, (40, 40, 40)))
    pixels = np.asarray(image).copy()
    shades = np.linspace(248, 254, BODY[2] - BODY[0] + 1).round().astype(np.uint8)
    pixels[BODY[1] : BODY[3] + 1, BODY[0] : BODY[2] + 1] = shades[None, :, None]
    return Image.fromarray(pixels)


def test_carcasa_blanca_perdida_como_en_el_ts233():
    whole = _mask((STRIP[0], STRIP[1], BODY[2], BODY[3]))
    result = cut_out(_bytes(_white_nas()), Models(main=_mask(STRIP), boosted=whole))

    assert result.method is Method.REBUILT
    alpha = _alpha(result)
    assert (alpha[66:335, 106:295] == 255).all(), "la carcasa entera, opaca"
    assert (alpha[:50] == 0).all() and (alpha[:, 312:] == 0).all(), "el fondo, fuera"


def test_carcasa_blanca_que_ningun_modelo_ve_no_se_publica_recortada():
    result = cut_out(_bytes(_white_nas()), Models(main=_mask(STRIP)))
    assert result.method is Method.FRAMED
    alpha, side = _alpha(result), result.image.width
    middle = slice(side // 8, -(side // 8))
    assert (alpha[middle] == 255).all() and (alpha[:, middle] == 255).all(), "la foto entera, opaca"


def test_pieza_oscura_perdida():
    """No es cosa solo del blanco: isnet también borra básculas de cristal negro."""
    glass, phone = (60, 60, 340, 340), (40, 200, 110, 350)
    photo = _photo((glass, (35, 44, 59)), (phone, (90, 120, 200)))
    result = cut_out(_bytes(photo), Models(main=_mask(phone)))
    assert result.method is Method.REBUILT
    assert (_alpha(result)[66:335, 116:335] == 255).all()


def test_interior_semitransparente_se_rehace():
    box = (80, 80, 320, 320)
    mask = _mask(box)
    ImageDraw.Draw(mask).rectangle((120, 120, 240, 240), fill=150)
    result = cut_out(_bytes(_photo((box, (200, 200, 205)))), Models(main=mask, second=_mask(box)))
    assert result.method is Method.REBUILT
    assert (_alpha(result)[90:310, 90:310] == 255).all()


def test_un_recorte_bueno_no_cambia_salvo_las_manchas_del_interior():
    box = (80, 80, 320, 320)
    photo = _photo((box, (30, 60, 90)))
    mask = _mask(box).filter(ImageFilter.GaussianBlur(1))
    ImageDraw.Draw(mask).rectangle((180, 180, 220, 220), fill=235)
    models = Models(main=mask)
    result = cut_out(_bytes(photo), models)

    assert result.method is Method.CUTOUT
    assert models.calls == [MAIN_MODEL, SECOND_MODEL], "la tercera pasada, solo si hay pérdida"
    alpha, before = _alpha(result), np.asarray(mask)
    assert (alpha[90:310, 90:310] == 255).all()
    edge = np.ones_like(before, dtype=bool)
    edge[86:315, 86:315] = False
    assert (alpha[edge] == before[edge]).all(), "el contorno, idéntico"


def test_la_sombra_no_cuenta_como_producto_perdido():
    box = (100, 80, 300, 280)
    photo = _photo((box, (60, 60, 65)))
    pixels = np.asarray(photo).astype(np.float32).copy()
    for step in range(60):  # de 195 junto al producto a 255
        pixels[281 + step, 90:311] = 195 + step
    result = cut_out(_bytes(Image.fromarray(pixels.astype(np.uint8))), Models(main=_mask(box)))
    assert result.method is Method.CUTOUT
    assert (_alpha(result)[290:] == 0).all()


def test_el_hueco_de_un_aro_sigue_vacio_al_rehacer():
    ring, hole, box = (40, 40, 220, 220), (80, 80, 180, 180), (260, 60, 370, 340)
    photo = _photo((ring, (50, 50, 50)), (hole, (255, 255, 255)), (box, (120, 60, 60)))
    main = _mask(ring)
    ImageDraw.Draw(main).rectangle(hole, fill=0)
    result = cut_out(_bytes(photo), Models(main=main))
    alpha = _alpha(result)
    assert result.method is Method.REBUILT
    assert (alpha[86:175, 86:175] == 0).all()
    assert (alpha[66:335, 266:365] == 255).all()


def test_foto_sin_fondo_liso_sale_entera_en_tarjeta():
    noise = np.random.default_rng(1).integers(0, 255, (300, 400, 3), dtype=np.uint8)
    models = Models(main=_mask())
    result = cut_out(_bytes(Image.fromarray(noise)), models)
    assert result.method is Method.FRAMED
    assert models.calls == []
    assert result.image.size == (400, 400)
    assert (np.asarray(result.image.convert("RGB"))[50:350] == noise).all(), "la foto original, sin tocar"
    assert _alpha(result)[0, 0] == 0 and _alpha(result)[200, 200] == 255


def test_mancha_clara_enorme_sin_borde_va_a_la_tarjeta():
    """Un degradado casi blanco puede ser sombra o carcasa: ante la duda, la foto entera."""
    photo = _photo(((190, 190, 210, 210), (30, 30, 30)))
    rows, columns = np.mgrid[0:SIZE, 0:SIZE]
    radius = np.hypot(rows - 200, columns - 200)
    glow = np.clip(255 - (170 - radius) / 10, 0, 255)
    pixels = np.minimum(np.asarray(photo).astype(np.float32), glow[..., None])
    result = cut_out(_bytes(Image.fromarray(pixels.astype(np.uint8))), Models(main=_mask((190, 190, 210, 210))))
    assert result.method is Method.FRAMED


def test_foto_grande_se_reduce_antes_de_pedir_las_mascaras():
    big = _photo(((80, 80, 320, 320), (30, 60, 90))).resize((1600, 1600))

    def models(photo, _model):
        size = Image.open(io.BytesIO(photo)).size
        assert size == (1000, 1000)
        return _bytes(_mask((80, 80, 320, 320)).resize(size))

    assert cut_out(_bytes(big), models).image.size == (1000, 1000)


def test_mascara_de_otro_tamano_es_un_error():
    with pytest.raises(ValueError):
        cut_out(_bytes(_photo(((80, 80, 320, 320), (0, 0, 0)))), lambda *_: _bytes(Image.new("L", (10, 10))))


def test_componentes_conexas():
    mask = np.array([[1, 1, 0, 1], [0, 1, 0, 1], [1, 0, 0, 1], [1, 1, 1, 1], [0, 0, 0, 0], [1, 0, 1, 0]], dtype=bool)
    labels, count = cutout._label(mask)
    assert count == 4
    assert labels[0, 0] == labels[1, 1] and labels[0, 3] == labels[2, 0] == labels[3, 2]
    assert len({labels[0, 0], labels[0, 3], labels[5, 0], labels[5, 2]}) == 4
    assert ((labels > 0) == mask).all()
    assert cutout._label(np.zeros((3, 3), dtype=bool))[1] == 0
