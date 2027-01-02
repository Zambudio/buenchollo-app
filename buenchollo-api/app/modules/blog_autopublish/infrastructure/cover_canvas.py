"""Lienzo de las portadas: pone el producto que pintó la IA sobre el azul de la marca. El color, la
luz, la sombra, el tamaño y el centrado salen de aquí, así que son iguales en todas."""

from __future__ import annotations

import io
from functools import lru_cache

import numpy as np
from PIL import Image, ImageColor, ImageDraw, ImageFilter

from app.modules.blog_autopublish.domain.cover_style import (
    BACKGROUND_EDGE,
    BACKGROUND_LIGHT,
    PRODUCT_AREA,
    PRODUCT_HEIGHT,
    PRODUCT_WIDTH,
    SHADOW,
    SHADOW_OFFSET,
)
from app.modules.blog_autopublish.infrastructure.image_tools import ImageProcessingError

SIZE = (1536, 864)  # 16:9
_SOLID = 200  # opacidad desde la que es producto; por debajo, borde suavizado o humo
_MIN_AREA = 0.01  # de lo que pintó la IA
_MAX_AREA = 0.95


def _cut_out(image: bytes) -> Image.Image:
    """El producto, recortado a su contorno. Fuera de él, la IA deja a veces un velo o un resplandor: se quita."""
    picture = Image.open(io.BytesIO(image)).convert("RGBA")
    alpha = picture.getchannel("A")
    solid = alpha.point(lambda value: 255 if value >= _SOLID else 0)
    covered = np.count_nonzero(np.asarray(solid)) / (picture.width * picture.height)
    if not _MIN_AREA <= covered <= _MAX_AREA:
        raise ImageProcessingError("la imagen no trae el producto recortado, sin fondo")
    # Lo que se alcanza desde fuera sin cruzar el producto. Dentro, un cristal puede ser translúcido.
    outside = Image.new("L", (picture.width + 2, picture.height + 2), 0)
    outside.paste(solid, (1, 1))
    ImageDraw.floodfill(outside, (0, 0), 128)
    outside = outside.crop((1, 1, picture.width + 1, picture.height + 1)).point(lambda value: 255 if value == 128 else 0)
    edge = solid.filter(ImageFilter.MaxFilter(3))  # el borde suavizado se conserva
    dirty = (np.asarray(outside) > 0) & (np.asarray(edge) == 0)
    # El borde suavizado toma el tono más oscuro de al lado, que es la tinta: si no, queda un hilo claro.
    ink = Image.new("RGB", picture.size, "white")
    ink.paste(picture, mask=solid)
    picture.paste(ink.filter(ImageFilter.MinFilter(5)), mask=outside)
    clean = np.where(dirty, 0, np.asarray(alpha))
    # El modelo no pasa de 254: sin esto, el fondo se transparenta.
    clean = np.where(clean >= 250, 255, clean).astype(np.uint8)
    picture.putalpha(Image.fromarray(clean))
    return picture.crop(Image.fromarray(clean).getbbox())


@lru_cache(maxsize=1)
def _background() -> Image.Image:
    """Azul con una luz suave arriba a la izquierda del centro, de donde viene la del producto."""
    width, height = SIZE
    y, x = np.mgrid[0:height, 0:width]
    distance = np.clip(np.hypot((x / width - 0.44), (y / height - 0.40) / 1.3) / 0.62, 0, 1)[..., None]
    distance = distance * distance * (3 - 2 * distance)
    light, edge = (np.array(ImageColor.getrgb(colour)) for colour in (BACKGROUND_LIGHT, BACKGROUND_EDGE))
    noise = np.random.default_rng(1).uniform(0, 1, (height, width, 1))  # sin él, el degradado sale a franjas
    return Image.fromarray(np.clip(light + (edge - light) * distance + noise, 0, 255).astype(np.uint8))


def compose_cover(image: bytes) -> bytes:
    """Portada 16:9 (PNG) con el producto de `image` (PNG sin fondo)."""
    product = _cut_out(image)
    width, height = SIZE
    # Manda la superficie, para que uno alargado y uno cuadrado pesen lo mismo a la vista.
    scale = min(
        width * PRODUCT_WIDTH / product.width,
        height * PRODUCT_HEIGHT / product.height,
        (width * height * PRODUCT_AREA / (product.width * product.height)) ** 0.5,
    )
    product = product.resize((round(product.width * scale), round(product.height * scale)), Image.LANCZOS)
    left, top = (width - product.width) // 2, (height - product.height) // 2
    cover = _background().copy()
    alpha = product.getchannel("A")
    cover.paste(SHADOW, (left + SHADOW_OFFSET, top + SHADOW_OFFSET), alpha)
    cover.paste(product, (left, top), alpha)
    out = io.BytesIO()
    cover.save(out, format="PNG", compress_level=1)  # de paso: se publica en WebP
    return out.getvalue()
