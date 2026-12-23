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


def test_borde_que_solo_ve_la_pasada_oscurecida_va_a_la_tarjeta():
    """El TS-233: la carcasa se recupera, pero su borde lo dibujan los bloques del
    JPEG y sale a escalones. Mejor la foto entera."""
    whole = _mask((STRIP[0], STRIP[1], BODY[2], BODY[3]))
    result = cut_out(_bytes(_white_nas()), Models(main=_mask(STRIP), boosted=whole))
    assert result.method is Method.FRAMED
    alpha, side = _alpha(result), result.image.width
    middle = slice(side // 8, -(side // 8))
    assert (alpha[middle] == 255).all() and (alpha[:, middle] == 255).all(), "la foto entera, opaca"


def test_carcasa_blanca_que_ve_el_segundo_modelo_sale_con_su_contorno():
    whole = _mask((STRIP[0], STRIP[1], BODY[2], BODY[3]))
    result = cut_out(_bytes(_white_nas()), Models(main=_mask(STRIP), second=whole))
    assert result.method is Method.REBUILT
    alpha = _alpha(result)
    assert (alpha[66:335, 106:295] == 255).all(), "la carcasa entera, opaca"
    assert (alpha[:56] == 0).all() and (alpha[:, 305:] == 0).all(), "el fondo, fuera"


def test_los_dientes_de_verdad_no_cuentan_como_borde_a_escalones():
    teeth = [((60 + 20 * k, 40, 69 + 20 * k, 79), (50, 50, 50)) for k in range(14)]
    body = (60, 80, 340, 340)
    photo = _photo((body, (50, 50, 50)), *teeth)
    result = cut_out(_bytes(photo), Models(main=_mask((60, 200, 340, 340))))
    assert result.method is Method.REBUILT
    alpha = _alpha(result)
    assert alpha[50:70, 64].min() == 255 and alpha[50:70, 75].max() == 0


def test_el_soporte_que_cruza_la_foto_no_es_producto():
    """La cámara sobre el borde de un monitor: el recorte de hoy ya está bien."""
    camera, bar = (120, 100, 280, 240), (0, 241, SIZE - 1, 265)
    photo = _photo((camera, (40, 40, 40)), (bar, (60, 60, 60)))
    main = _mask(camera)
    result = cut_out(_bytes(photo), Models(main=main))
    assert result.method is Method.CUTOUT
    assert (_alpha(result) == np.asarray(main)).all()


def test_un_producto_que_llega_a_los_lados_no_es_un_soporte():
    left, right = (0, 150, 180, 250), (181, 150, SIZE - 1, 250)
    photo = _photo((left, (40, 40, 40)), (right, (120, 60, 60)))
    result = cut_out(_bytes(photo), Models(main=_mask(left)))
    assert result.method is Method.REBUILT
    assert (_alpha(result)[156:245, 6:-6] == 255).all()


def test_el_suelo_claro_pegado_al_producto_se_quita():
    """La tira blanca de la Renpho Elis 1: se desvanece hacia el fondo."""
    glass, phone = (60, 60, 340, 380), (40, 200, 110, 350)
    photo = _photo((glass, (35, 44, 59)), (phone, (90, 120, 200)))
    pixels = np.asarray(photo).copy()
    for row in range(381, SIZE):
        fade = np.abs(np.arange(120, 341) - 230) / 110 * 25  # se apaga hacia los lados
        pixels[row, 120:341] = (230 + fade)[:, None]
    result = cut_out(_bytes(Image.fromarray(pixels)), Models(main=_mask(phone)))
    assert result.method is Method.REBUILT
    alpha = _alpha(result)
    assert (alpha[66:375, 116:335] == 255).all()
    assert (alpha[385:] == 0).all()


def test_un_accesorio_claro_y_pequeno_no_es_un_resto():
    mouse, plug, cap = (60, 60, 260, 260), (320, 300, 340, 320), (320, 321, 340, 340)
    photo = _photo((mouse, (60, 60, 60)), (plug, (228, 228, 228)), (cap, (30, 30, 30)))
    result = cut_out(_bytes(photo), Models(main=_mask(mouse)))
    assert result.method is Method.REBUILT
    assert (_alpha(result)[304:316, 324:336] == 255).all()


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


@pytest.mark.parametrize("extra", [30, 100])
def test_mascara_con_fondo_de_mas_va_a_la_tarjeta(extra):
    """u2net no pierde nada, pero se lleva un bloque de fondo alrededor."""
    left, right = (120, 120, 180, 280), (181, 120, 280, 280)
    photo = _photo((left, (40, 40, 40)), (right, (120, 60, 60)))
    wide = _mask((120 - extra, 120 - extra, 280 + extra, 280 + extra))
    result = cut_out(_bytes(photo), Models(main=_mask(left), second=wide))
    assert result.method is Method.FRAMED


def test_recorte_normal_con_fondo_de_mas_va_a_la_tarjeta():
    box = (120, 120, 280, 280)
    result = cut_out(_bytes(_photo((box, (40, 40, 40)))), Models(main=_mask((90, 90, 310, 310))))
    assert result.method is Method.FRAMED


def test_mascara_que_da_la_foto_entera_por_producto_va_a_la_tarjeta():
    """isnet pierde la mitad y u2net responde todo blanco: saldría un cuadrado blanco."""
    left, right = (120, 120, 180, 280), (181, 120, 280, 280)
    photo = _photo((left, (40, 40, 40)), (right, (120, 60, 60)))
    result = cut_out(_bytes(photo), Models(main=_mask(left), second=_mask((0, 0, SIZE, SIZE))))
    assert result.method is Method.FRAMED


def test_unos_pixeles_de_borde_suave_no_son_fondo_de_mas():
    box = (120, 120, 280, 280)
    result = cut_out(_bytes(_photo((box, (40, 40, 40)))), Models(main=_mask((118, 118, 282, 282))))
    assert result.method is Method.CUTOUT


def test_foto_en_blanco_es_un_error_aunque_el_modelo_vea_algo():
    with pytest.raises(ValueError, match="ningún producto"):
        cut_out(_bytes(_photo()), Models(main=_mask((50, 50, 350, 350))))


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
