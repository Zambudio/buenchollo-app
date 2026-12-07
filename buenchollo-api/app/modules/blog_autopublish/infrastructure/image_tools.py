"""Tratamiento de imágenes con Pillow: foto de producto sin fondo en un lienzo fijo, portada a WebP
y rasterizado de las portadas SVG del formato antiguo."""

from __future__ import annotations

import io

from PIL import Image

# Lienzo de las fotos de producto (PNG transparente, cuadrado) y margen interior.
PRODUCT_CANVAS = 600
PRODUCT_PADDING = 24
COVER_MAX_WIDTH = 1600
PREVIEW_MAX_SIDE = 512
# Un recorte que deja menos de esto del lienzo es que rembg se ha comido el producto.
MIN_SUBJECT_RATIO = 0.08


class ImageProcessingError(ValueError):
    pass


def product_canvas(png: bytes) -> bytes:
    """Recorta el margen transparente y centra el producto en un lienzo cuadrado
    fijo: todas las fotos de un artículo salen del mismo tamaño y proporción."""
    image = Image.open(io.BytesIO(png)).convert("RGBA")
    bbox = image.getchannel("A").point(lambda a: 255 if a > 8 else 0).getbbox()
    if not bbox:
        raise ImageProcessingError("La imagen sin fondo quedó vacía")
    width, height = bbox[2] - bbox[0], bbox[3] - bbox[1]
    if width * height < MIN_SUBJECT_RATIO * image.width * image.height:
        raise ImageProcessingError("El recorte sin fondo es demasiado pequeño")
    subject = image.crop(bbox)
    inner = PRODUCT_CANVAS - 2 * PRODUCT_PADDING
    scale = inner / max(width, height)
    subject = subject.resize((max(1, round(width * scale)), max(1, round(height * scale))), Image.LANCZOS)
    canvas = Image.new("RGBA", (PRODUCT_CANVAS, PRODUCT_CANVAS), (0, 0, 0, 0))
    canvas.paste(subject, ((PRODUCT_CANVAS - subject.width) // 2, (PRODUCT_CANVAS - subject.height) // 2), subject)
    out = io.BytesIO()
    canvas.save(out, format="PNG", optimize=True)
    return out.getvalue()


def rasterize_svg(svg: bytes, width: int = COVER_MAX_WIDTH) -> bytes:
    import resvg_py  # import diferido: solo lo usan las portadas SVG del formato antiguo

    data = resvg_py.svg_to_bytes(svg_string=svg.decode("utf-8"), width=width)
    return bytes(data)


def to_cover_webp(image: bytes) -> bytes:
    picture = Image.open(io.BytesIO(image))
    picture = picture.convert("RGBA" if picture.mode in ("RGBA", "LA", "P") else "RGB")
    if picture.width > COVER_MAX_WIDTH:
        ratio = COVER_MAX_WIDTH / picture.width
        picture = picture.resize((COVER_MAX_WIDTH, round(picture.height * ratio)), Image.LANCZOS)
    out = io.BytesIO()
    picture.save(out, format="WEBP", quality=85, method=6)
    return out.getvalue()


def preview_jpeg(image: bytes) -> bytes:
    """Miniatura para que la IA compare portadas sin gastar tokens de más."""
    picture = Image.open(io.BytesIO(image)).convert("RGB")
    picture.thumbnail((PREVIEW_MAX_SIDE, PREVIEW_MAX_SIDE), Image.LANCZOS)
    out = io.BytesIO()
    picture.save(out, format="JPEG", quality=80)
    return out.getvalue()
