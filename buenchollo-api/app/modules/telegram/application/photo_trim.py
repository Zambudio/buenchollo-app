"""Recorte del borde blanco de la foto de producto (en memoria, sin tocar la
original). Las fotos de Amazon llegan con mucho margen y el producto quedaría
pequeño en la tarjeta. Mismo criterio que Chollorreria (su ADR-010)."""

import io
import logging

from PIL import Image, ImageChops, ImageOps

logger = logging.getLogger(__name__)

# Casi blanco: tolera el ruido JPEG alrededor del #FFFFFF. Un producto blanco se
# detecta igual por su contorno gris y su sombra.
_WHITE = 245
_ALPHA = 16
# Píxeles de contenido para que una fila o columna cuente como producto (ignora motas).
_MIN_LINE_PIXELS = 3
# Contenido menor que esto: no es el producto, no se recorta.
_MIN_CONTENT_FRACTION = 0.005
_PAD_FRACTION = 0.03
_MAX_PIXELS = 24_000_000


def _content_mask(img: Image.Image) -> Image.Image:
    rgba = img.convert("RGBA")
    alpha = rgba.getchannel("A")
    if alpha.getextrema()[0] < 255:
        return alpha.point(lambda v: 255 if v > _ALPHA else 0)
    r, g, b, _ = (c.point(lambda v: 255 if v < _WHITE else 0) for c in rgba.split())
    return ImageChops.lighter(ImageChops.lighter(r, g), b)


def _span(counts: list[float]) -> tuple[int, int] | None:
    hits = [i for i, n in enumerate(counts) if n >= _MIN_LINE_PIXELS - 0.5]
    if not hits:
        return None
    start, end = hits[0], hits[-1] + 1
    # La punta fina de un producto sigue pegada a él; una mota suelta, no.
    while start > 0 and counts[start - 1] >= 0.5:
        start -= 1
    while end < len(counts) and counts[end] >= 0.5:
        end += 1
    return start, end


def content_box(img: Image.Image) -> tuple[int, int, int, int] | None:
    w, h = img.size
    ones = _content_mask(img).point(lambda v: 1 if v else 0).convert("F")
    cols, rows = ones.resize((w, 1), Image.BOX), ones.resize((1, h), Image.BOX)
    xs = _span([cols.getpixel((i, 0)) * h for i in range(w)])
    ys = _span([rows.getpixel((0, i)) * w for i in range(h)])
    if xs is None or ys is None or (xs[1] - xs[0]) * (ys[1] - ys[0]) < _MIN_CONTENT_FRACTION * w * h:
        return None
    pad = round(max(xs[1] - xs[0], ys[1] - ys[0]) * _PAD_FRACTION)
    return max(0, xs[0] - pad), max(0, ys[0] - pad), min(w, xs[1] + pad), min(h, ys[1] + pad)


def trim_white_margin(raw: bytes) -> bytes:
    """La foto sin su borde blanco; la original si no hay nada que recortar o falla."""
    try:
        with Image.open(io.BytesIO(raw)) as img:
            if img.width * img.height > _MAX_PIXELS:
                return raw
            img = ImageOps.exif_transpose(img)
            box = content_box(img)
            if box is None or box == (0, 0, *img.size):
                return raw
            out = io.BytesIO()
            img.crop(box).convert("RGBA").save(out, format="PNG")
            return out.getvalue()
    except Exception:
        logger.info("No se pudo recortar el margen de la foto; se usa entera", exc_info=True)
        return raw
