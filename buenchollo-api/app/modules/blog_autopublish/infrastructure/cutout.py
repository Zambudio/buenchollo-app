"""Recorte de la foto de producto con comprobación de que no se ha perdido nada.

El modelo de recorte (isnet) a veces descarta partes del producto: carcasas
blancas, cristales oscuros, una caja detrás… Las fotos principales de Amazon
llevan fondo liso, así que lo que el modelo quita se puede contrastar con el
color del fondo:

1. Si isnet no ha perdido nada, se usa su recorte tal cual.
2. Si ha perdido algo, se rehace juntando isnet, u2net, una pasada con los
   blancos oscurecidos y las piezas que el color demuestra que no son fondo.
3. Si ni así es fiable, la foto original entera sobre una tarjeta clara.

Solo se decide qué píxeles se ven: nunca se pinta ni se inventa producto."""

from __future__ import annotations

import io
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from enum import Enum

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

# Los dos con licencia apta para uso comercial (Apache-2.0); bria-rmbg, el modelo
# por defecto del servidor, es CC BY-NC.
MAIN_MODEL = "isnet-general-use"
SECOND_MODEL = "u2net"  # se equivoca en otras fotos que isnet: acierta en cajas y carcasas blancas

_WORK_SIDE = 1000  # el lienzo final es de 600: más resolución no se ve
_REFERENCE_SIDE = 500  # tamaño normal de las fotos de Amazon; los radios van en esta escala
_FLAT = 2  # diferencia con el fondo que aún es fondo (ruido del JPEG)
_MIN_UNIFORM_BORDER = 0.75  # con menos borde liso, la foto no tiene fondo que quitar
_MAX_LOST = 0.015  # parte del producto que puede faltar sin rehacer el recorte
_MAX_TRANSLUCENT = 0.025  # ídem con interior semitransparente (manchas)
_MIN_PIECE = 0.004  # trozos más pequeños son ruido
_MAX_PALE_SHADOW = 0.25  # una «sombra» clara y gris mayor que esto puede ser una carcasa blanca
_GAMMA = 10  # 248 → 193 con fondo 255: la carcasa blanca deja de confundirse con el fondo

# (foto PNG, modelo) → máscara en escala de grises, del tamaño de la foto
MaskFn = Callable[[bytes, str], bytes]


class Method(str, Enum):
    CUTOUT = "recorte"
    REBUILT = "recorte rehecho"
    FRAMED = "foto original en tarjeta clara"


@dataclass(frozen=True)
class Cutout:
    image: Image.Image  # RGBA
    method: Method


def cut_out(photo: bytes, mask_of: MaskFn) -> Cutout:
    image = _load(photo)
    pixels = np.asarray(image).astype(np.float32)
    scene = _Scene(pixels)
    if not scene.uniform:
        return Cutout(_framed(image, None), Method.FRAMED)

    png = _png(image)
    main_mask = _mask(mask_of(png, MAIN_MODEL), image)
    main = np.asarray(main_mask) >= 128
    second = np.asarray(_mask(mask_of(png, SECOND_MODEL), image)) >= 128
    if not scene.has_loss(np.asarray(main_mask), second):
        return Cutout(_apply(image, _solid(main_mask, scene.core(main))), Method.CUTOUT)

    boosted = np.asarray(_mask(mask_of(_darken_whites(pixels), MAIN_MODEL), image)) >= 128
    product = scene.rebuild(main, second, boosted)
    if product is None:
        return Cutout(_framed(image, scene.content_box()), Method.FRAMED)
    # Nunca menos de lo que ya daba el recorte normal.
    mask = ImageChops.lighter(_soft_edges(product, scene.scale), main_mask)
    return Cutout(_apply(image, mask), Method.REBUILT)


# ── análisis contra el color del fondo ───────────────────────────────────────


@dataclass(frozen=True)
class _Piece:
    """Trozo que no es fondo y que los modelos han quitado."""

    mask: np.ndarray
    kind: str  # "lost" (producto), "shadow" (sombra o brillo) o "hole" (hueco)
    pale: bool


class _Scene:
    def __init__(self, pixels: np.ndarray) -> None:
        self.scale = max(1, round(max(pixels.shape[:2]) / _REFERENCE_SIDE))
        border = np.concatenate([pixels[0], pixels[-1], pixels[:, 0], pixels[:, -1]])
        background = np.median(border, axis=0)
        self.uniform = bool((np.abs(border - background).max(axis=1) <= 5).mean() >= _MIN_UNIFORM_BORDER)
        self._distance = np.abs(pixels - background).max(axis=2)
        self._colour = pixels.max(axis=2) - pixels.min(axis=2)
        self._outside = _connected_to_border(self._distance <= _FLAT)
        self._inside = ~self._outside
        self._area = max(1, int(self._inside.sum()))
        self._depth = {k: _erode(self._inside, k * self.scale) for k in (1, 3, 7, 11)}

    def content_box(self) -> tuple[int, int, int, int] | None:
        return Image.fromarray(_open(self._inside, 1).astype(np.uint8) * 255).getbbox()

    def core(self, main: np.ndarray) -> np.ndarray:
        """Interior del producto. Sin los huecos a medio borrar (el centro de un anillo)."""
        return _erode(main, 4 * self.scale) & (self._distance > _FLAT)

    def has_loss(self, main_mask: np.ndarray, second: np.ndarray) -> bool:
        main = main_mask >= 128
        translucent = self.core(main) & (main_mask < 230)
        if translucent.sum() > _MAX_TRANSLUCENT * self._area:
            return True
        lost = np.zeros_like(main)
        for piece in self._pieces(main, thickness=3):
            if piece.kind == "lost":
                lost |= piece.mask
            elif piece.kind == "shadow":
                # Cuerpo y sombra pueden ir en el mismo trozo: decide el segundo modelo.
                lost |= _open(piece.mask & second, 2 * self.scale)
                if piece.pale and piece.mask.sum() > _MAX_PALE_SHADOW * self._area:
                    return True
        return bool(lost.sum() > _MAX_LOST * self._area)

    def rebuild(self, main: np.ndarray, second: np.ndarray, boosted: np.ndarray) -> np.ndarray | None:
        product = (main | second) & (self._inside | boosted)
        shadow = np.zeros_like(main)
        whitish = False
        for piece in self._pieces(product):
            if piece.kind != "hole" and piece.pale and (piece.mask & ~boosted).sum() > _MAX_PALE_SHADOW * self._area:
                # Una mancha casi blanca que ni la pasada oscurecida ve: puede ser
                # sombra o carcasa, y su borde con el fondo no se puede fijar.
                return None
            if piece.kind == "lost":
                product = product | piece.mask
                whitish |= piece.pale and piece.mask.sum() > 0.25 * self._area
            elif piece.kind == "shadow":
                shadow |= piece.mask
        shadow = _dilate(shadow, 3 * self.scale)
        # Blanco que se confunde con el fondo: solo lo ve la pasada oscurecida. Con
        # cuerpo, porque en el contorno recoge también ruido del JPEG.
        extra = boosted & ~product & ~shadow
        product = product | self._sizeable(_open(extra, 2 * self.scale))
        if whitish:
            # Una carcasa casi blanca se funde con el fondo (254 frente a 255): se
            # sigue su borde hasta el último tono distinto y se alisan los bloques
            # del JPEG, que solo tocan lo casi blanco.
            trace = product | ((self._distance >= 1) & ~shadow & _dilate(product, 8 * self.scale))
            product = _open(trace, 6 * self.scale) | (product & (self._distance > 12))
        product = product | ~_connected_to_border(~product)  # motas interiores
        for hole in self._holes(main, main | second | boosted):
            product = product & ~_dilate(hole, self.scale)
        return product

    def _holes(self, main: np.ndarray, voted: np.ndarray) -> Iterator[np.ndarray]:
        yield from (piece.mask for piece in self._pieces(main) if piece.kind == "hole")
        # Fondo encerrado que ningún modelo da por producto. El contorno tiene que
        # contrastar: el blanco quemado de una caja también es liso, pero sin borde.
        flat = _open(self._inside & (self._distance <= _FLAT), self.scale)
        labels, count = _label(self._sizeable(flat & ~voted))
        for index in range(1, count + 1):
            hole = labels == index
            around = _dilate(hole, 3 * self.scale) & ~hole
            if np.percentile(self._distance[around], 60) >= 60:
                yield hole

    def _sizeable(self, mask: np.ndarray) -> np.ndarray:
        labels, count = _label(mask)
        big = np.bincount(labels.ravel(), minlength=count + 1) >= _MIN_PIECE * self._area
        big[0] = False
        return big[labels]

    def _pieces(self, product: np.ndarray, thickness: int = 2) -> list[_Piece]:
        rest = _open(self._inside & ~product, thickness * self.scale)
        labels, count = _label(self._sizeable(rest))
        return [self._classify(labels == index, product) for index in range(1, count + 1)]

    def _classify(self, piece: np.ndarray, product: np.ndarray) -> _Piece:
        around = _dilate(piece, 3 * self.scale) & ~piece
        distance = self._distance[piece]
        pale = float(np.median(distance)) <= 15 and float(np.median(self._colour[piece])) <= 12
        if (around & self._outside).sum() < 0.02 * around.sum():
            flat = (distance <= _FLAT).mean()
            enclosed = (around & product).sum() >= 0.9 * around.sum()
            return _Piece(piece, "hole" if enclosed and flat >= 0.5 else "lost", pale)
        # Una sombra nace del color del fondo y crece hacia el producto; una
        # pieza del producto empieza con un escalón, aunque sea blanca.
        edge = self._median(piece & self._depth[1] & ~self._depth[3])
        inner = self._median(piece & self._depth[7] & ~self._depth[11])
        if edge is None:
            return _Piece(piece, "shadow", pale)
        grows = inner is None or inner >= 1.25 * edge
        return _Piece(piece, "shadow" if edge <= 12 and grows else "lost", pale)

    def _median(self, where: np.ndarray) -> float | None:
        return float(np.median(self._distance[where])) if where.sum() > 8 else None


# ── imagen ───────────────────────────────────────────────────────────────────


def _load(photo: bytes) -> Image.Image:
    image = ImageOps.exif_transpose(Image.open(io.BytesIO(photo)))
    if image.has_transparency_data:
        image = image.convert("RGBA")
        image = Image.alpha_composite(Image.new("RGBA", image.size, "white"), image)
    image = image.convert("RGB")
    image.thumbnail((_WORK_SIDE, _WORK_SIDE), Image.LANCZOS)
    return image


def _png(image: Image.Image) -> bytes:
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def _darken_whites(pixels: np.ndarray) -> bytes:
    return _png(Image.fromarray((255 * (pixels / 255) ** _GAMMA).astype(np.uint8)))


def _mask(png: bytes, image: Image.Image) -> Image.Image:
    mask = Image.open(io.BytesIO(png)).convert("L")
    if mask.size != image.size:
        raise ValueError("la máscara no tiene el tamaño de la foto")
    return mask


def _apply(image: Image.Image, mask: Image.Image) -> Image.Image:
    """Igual que el recorte de rembg: el color se atenúa con la máscara y así
    el borde no deja un hilo blanco sobre la web oscura."""
    return Image.composite(image.convert("RGBA"), Image.new("RGBA", image.size, 0), mask)


def _solid(mask: Image.Image, core: np.ndarray) -> Image.Image:
    """El interior, opaco: un 90 % del modelo se ve como una mancha oscura."""
    return ImageChops.lighter(mask, Image.fromarray(core.astype(np.uint8) * 255))


def _soft_edges(product: np.ndarray, scale: int) -> Image.Image:
    inner = Image.fromarray(_erode(product, scale).astype(np.uint8) * 255)
    return inner.filter(ImageFilter.GaussianBlur(0.8 * scale))


def _framed(image: Image.Image, box: tuple[int, int, int, int] | None) -> Image.Image:
    """La foto original sobre una tarjeta clara de esquinas redondeadas. `box`
    recorta solo fondo liso, para que el producto se vea grande."""
    if box:
        image = image.crop(box)
        side = round(max(image.size) * 1.12)
    else:
        side = max(image.size)
    card = Image.new("RGB", (side, side), "white")
    card.paste(image, ((side - image.width) // 2, (side - image.height) // 2))
    corners = Image.new("L", (side * 2, side * 2), 0)
    ImageDraw.Draw(corners).rounded_rectangle((0, 0, side * 2 - 1, side * 2 - 1), radius=side // 8, fill=255)
    card.putalpha(corners.resize((side, side), Image.LANCZOS))
    return card


# ── morfología ───────────────────────────────────────────────────────────────


def _filter(mask: np.ndarray, kind, radius: int) -> np.ndarray:
    return np.asarray(Image.fromarray(mask.astype(np.uint8) * 255).filter(kind(2 * radius + 1))) > 0


def _erode(mask: np.ndarray, radius: int) -> np.ndarray:
    return _filter(mask, ImageFilter.MinFilter, radius)


def _dilate(mask: np.ndarray, radius: int) -> np.ndarray:
    return _filter(mask, ImageFilter.MaxFilter, radius)


def _open(mask: np.ndarray, radius: int) -> np.ndarray:
    return _dilate(_erode(mask, radius), radius)


def _connected_to_border(mask: np.ndarray) -> np.ndarray:
    labels, count = _label(mask)
    touching = np.zeros(count + 1, dtype=bool)
    for edge in (labels[0], labels[-1], labels[:, 0], labels[:, -1]):
        touching[edge] = True
    touching[0] = False
    return touching[labels]


def _label(mask: np.ndarray) -> tuple[np.ndarray, int]:
    """Componentes conexas (4 vecinos) uniendo los tramos de cada fila."""
    height, width = mask.shape
    padded = np.zeros((height, width + 2), dtype=np.int8)
    padded[:, 1:-1] = mask
    steps = np.diff(padded, axis=1)
    rows, starts = np.nonzero(steps == 1)
    ends = np.nonzero(steps == -1)[1]
    parent = list(range(len(rows)))

    def root(node: int) -> int:
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    first = np.searchsorted(rows, np.arange(height + 1)).tolist()
    begin, stop = starts.tolist(), ends.tolist()
    for row in range(1, height):
        above, above_end = first[row - 1], first[row]
        for run in range(first[row], first[row + 1]):
            while above < above_end and stop[above] <= begin[run]:
                above += 1
            candidate = above
            while candidate < above_end and begin[candidate] < stop[run]:
                parent[root(candidate)] = root(run)
                candidate += 1
    roots = np.array([root(run) for run in range(len(rows))], dtype=np.int64)
    _, numbers = np.unique(roots, return_inverse=True)
    labels = np.zeros(mask.shape, dtype=np.int32)
    for run, number in enumerate(numbers.tolist()):
        labels[rows[run], begin[run]:stop[run]] = number + 1
    return labels, int(numbers.max()) + 1 if len(rows) else 0
