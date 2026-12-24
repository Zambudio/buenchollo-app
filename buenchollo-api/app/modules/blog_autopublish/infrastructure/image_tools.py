"""Tratamiento de imágenes con Pillow: foto de producto sin fondo en un lienzo fijo, recorte de la
portada generada a 16:9 y portada a WebP."""

from __future__ import annotations

import io

from PIL import Image

# Lienzo de las fotos de producto (WebP transparente, cuadrado) y margen interior.
PRODUCT_CANVAS = 600
PRODUCT_PADDING = 24
COVER_MAX_WIDTH = 1600
COVER_RATIO = (16, 9)
PREVIEW_MAX_SIDE = 512
# Un recorte que deja menos de esto de la foto no es un producto.
MIN_SUBJECT_RATIO = 0.08


class ImageProcessingError(ValueError):
    pass


def product_canvas(image: Image.Image) -> bytes:
    """Recorta el margen transparente y centra el producto en un lienzo cuadrado
    fijo: todas las fotos de un artículo salen del mismo tamaño y proporción.
    Sale en WebP: pesa varias veces menos que en PNG y también admite transparencia."""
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
    canvas.save(out, format="WEBP", quality=85, method=6)
    return out.getvalue()


def is_readable(image: bytes) -> bool:
    """¿Es una foto entera que Pillow sabe abrir?"""
    try:
        Image.open(io.BytesIO(image)).load()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return False
    return True


def crop_to_cover(image: bytes) -> bytes:
    """Recorte centrado al formato 16:9 de las portadas del blog (PNG)."""
    picture = Image.open(io.BytesIO(image)).convert("RGB")
    width, height = picture.width, picture.height
    if width * COVER_RATIO[1] > height * COVER_RATIO[0]:
        new_width = round(height * COVER_RATIO[0] / COVER_RATIO[1])
        left = (width - new_width) // 2
        picture = picture.crop((left, 0, left + new_width, height))
    else:
        new_height = round(width * COVER_RATIO[1] / COVER_RATIO[0])
        top = (height - new_height) // 2
        picture = picture.crop((0, top, width, top + new_height))
    out = io.BytesIO()
    picture.save(out, format="PNG")
    return out.getvalue()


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
