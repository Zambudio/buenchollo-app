"""Recorte de la foto de producto con comprobación de que no se ha perdido nada.

El modelo de recorte (isnet) a veces descarta partes del producto: carcasas
blancas, cristales oscuros, una caja detrás… Las fotos principales de Amazon
llevan fondo liso, así que lo que el modelo quita se puede contrastar con el
color del fondo:

1. Si isnet no ha perdido nada, se usa su recorte tal cual.
2. Si ha perdido algo y a la máscara de u2net no le falta nada, se usa esa.
3. Si no, se rehace juntando isnet, u2net, una pasada con los blancos
   oscurecidos y las piezas que el color demuestra que no son fondo.
4. Si no es fiable, o su borde sale a escalones porque el producto se confunde
   con el fondo, o la máscara se lleva fondo de más, la foto original entera
   sobre una tarjeta clara.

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
_MAX_SHADOW = 0.25  # una «sombra» mayor que esto puede ser una carcasa blanca
_FAINT = 12  # contraste con el fondo por debajo del cual el ruido del JPEG mueve el borde
_MAX_GUESSED = 0.02  # parte del contorno que puede quedar sin fijar
_MAX_BACKGROUND = 0.5  # parte del contorno que puede caer en pleno fondo liso
_PALE = 32  # gris casi blanco: suelo, halo o carcasa blanca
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
    support = scene.drop_support(main)
    second_mask = _mask(mask_of(png, SECOND_MODEL), image)
    second = (np.asarray(second_mask) >= 128) & ~support
    if not scene.has_loss(np.asarray(main_mask), second, support):
        # Junto a un soporte, los restos a medio borrar son suyos: no se hacen opacos.
        solid = main_mask if support.any() else _solid(main_mask, scene.core(main))
        return _finish(image, scene, solid, Method.CUTOUT)

    boosted = (np.asarray(_mask(mask_of(_darken_whites(pixels), MAIN_MODEL), image)) >= 128) & ~support
    product = scene.complete(main, second, boosted)
    if product is not None:
        # Los bordes suaves de los modelos, con el interior opaco y sin los huecos.
        reach = _dilate(product | main, 2 * scene.scale)
        soft = _solid(ImageChops.lighter(main_mask, second_mask), _erode(product, 2 * scene.scale))
        mask = ImageChops.darker(soft, Image.fromarray(reach.astype(np.uint8) * 255))
    else:
        product = scene.rebuild(main, second, boosted)
        if product is None:
            return _card(image, scene)
        # Nunca menos de lo que ya daba el recorte normal.
        mask = ImageChops.lighter(_soft_edges(product, scene.scale), main_mask)
    if scene.guessed_edge(product, main, second) > _MAX_GUESSED:
        return _card(image, scene)
    return _finish(image, scene, mask, Method.REBUILT)


def _finish(image: Image.Image, scene: _Scene, mask: Image.Image, method: Method) -> Cutout:
    if scene.edge_in_background(np.asarray(mask) >= 128) > _MAX_BACKGROUND:
        return _card(image, scene)
    return Cutout(_apply(image, mask), method)


def _card(image: Image.Image, scene: _Scene) -> Cutout:
    box = scene.content_box()
    if box is None:
        raise ValueError("la foto no tiene ningún producto")
    return Cutout(_framed(image, box), Method.FRAMED)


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
        self._set_outside(_connected_to_border(self._distance <= _FLAT))

    def _set_outside(self, outside: np.ndarray) -> None:
        self._outside = outside
        self._inside = ~outside
        self._area = max(1, int(self._inside.sum()))
        self._depth = {k: _erode(self._inside, k * self.scale) for k in (1, 3, 7, 11)}

    def drop_support(self, main: np.ndarray) -> np.ndarray:
        """Da por fondo lo que cruza la foto de lado a lado cuando el producto no
        llega a los lados: es donde se apoya (un monitor, una mesa)."""
        support = np.zeros_like(main)
        columns = np.nonzero(main.any(axis=0))[0]
        margin = 0.05 * main.shape[1]
        if len(columns) and columns[0] >= margin and columns[-1] < main.shape[1] - margin:
            lost = [piece.mask for piece in self._pieces(main) if piece.kind == "lost"]
            left, right = ([mask for mask in lost if mask[:, side].any()] for side in (0, -1))
            if left and right:
                support = np.logical_or.reduce(left + right)
                self._set_outside(self._outside | support)
        return support

    def content_box(self) -> tuple[int, int, int, int] | None:
        return Image.fromarray(_open(self._inside, 1).astype(np.uint8) * 255).getbbox()

    def edge_in_background(self, visible: np.ndarray) -> float:
        """Parte del contorno que está en pleno fondo liso, lejos del producto: la
        máscara se ha llevado un bloque de fondo. Se mira el contorno y no la
        superficie porque una carcasa blanca también puede ser lisa como el fondo."""
        r = self.scale  # el margen añadido hace contar también el borde de la foto
        edge = visible & ~_erode(np.pad(visible, r), r)[r:-r, r:-r]
        return float((edge & _erode(self._outside, 2 * self.scale)).sum() / max(1, edge.sum()))

    def core(self, main: np.ndarray) -> np.ndarray:
        """Interior del producto. Sin los huecos a medio borrar (el centro de un anillo)."""
        return _erode(main, 4 * self.scale) & (self._distance > _FLAT)

    def has_loss(self, main_mask: np.ndarray, second: np.ndarray, support: np.ndarray) -> bool:
        main = main_mask >= 128
        near = _dilate(support, 8 * self.scale)  # la pinza que lo agarra se confunde con él
        translucent = _apart(self.core(main) & (main_mask < 230), near)
        if translucent.sum() > _MAX_TRANSLUCENT * self._area:
            return True
        lost = np.zeros_like(main)
        for piece in self._pieces(main, thickness=3):
            if piece.kind == "lost":
                lost |= piece.mask
            elif piece.kind == "shadow":
                # Cuerpo y sombra pueden ir en el mismo trozo: decide el segundo modelo.
                lost |= _open(piece.mask & second, 2 * self.scale)
                if piece.pale and self._doubtful(piece, piece.mask):
                    return True
        return bool(_apart(lost, near).sum() > _MAX_LOST * self._area)

    def complete(self, main: np.ndarray, second: np.ndarray, boosted: np.ndarray) -> np.ndarray | None:
        """Una máscara de los modelos a la que no le falta nada, si la hay: su
        contorno es más limpio que el que sale de juntar piezas por color."""
        everything = main | second | boosted
        for mask in (second, main | second):
            mask = mask | ~_connected_to_border(~mask)
            missing = self._sizeable(_open(everything & ~mask, 2 * self.scale))
            pieces = self._pieces(mask)
            for piece in pieces:
                if piece.kind == "lost":
                    missing |= piece.mask
            if any(self._doubtful(piece, piece.mask) for piece in pieces):
                continue
            if missing.sum() <= _MAX_LOST * self._area:
                return self._pierce(mask, main, everything)
        return None

    def _doubtful(self, piece: _Piece, unseen: np.ndarray) -> bool:
        """Mancha grande que puede ser sombra o carcasa, sin forma de saberlo."""
        return (piece.kind == "shadow" or (piece.kind == "lost" and piece.pale)) and bool(
            unseen.sum() > _MAX_SHADOW * self._area
        )

    def guessed_edge(self, product: np.ndarray, main: np.ndarray, second: np.ndarray) -> float:
        """Parte del contorno que no se puede fijar: el producto casi no se
        distingue del fondo y ningún modelo ha visto ese borde en la foto normal.
        Ahí lo dibujan los bloques del JPEG y sale a escalones u ondulado. Los
        dientes de verdad (una rueda, un peine) contrastan y no cuentan."""
        r = self.scale
        edge = product & ~_erode(product, r)
        contrast = _filter_max(np.where(product, self._distance, 0), 3 * r)
        seen = np.zeros_like(product)
        for mask in (main, second):
            seen |= _dilate(mask, 3 * r) & ~_erode(mask, 3 * r)
        return float((edge & (contrast <= _FAINT) & ~seen).sum() / max(1, edge.sum()))

    def _pierce(self, product: np.ndarray, main: np.ndarray, voted: np.ndarray) -> np.ndarray:
        for hole in self._holes(main, voted):
            product = product & ~_dilate(hole, self.scale)
        return product

    def _without_residue(self, product: np.ndarray, voted: np.ndarray) -> np.ndarray:
        """Quita las tiras casi blancas y finas del contorno que ningún modelo ve en
        la foto normal: suelo o halo junto a un producto que contrasta mucho más."""

        def thin(tone: float, radius: int, near: int) -> np.ndarray:
            contrasts = _filter_max(self._distance, near * self.scale) > 3 * _PALE
            pale = product & contrasts & (self._distance <= tone)
            pad = radius * self.scale  # fuera de la foto no hay nada: el grosor acaba en su borde
            thick = _open(np.pad(pale, pad), pad)[pad:-pad, pad:-pad]
            return pale & ~_dilate(thick, 2 * self.scale)

        # El halo de un par de píxeles lo incluyen también los modelos.
        residue = (thin(_PALE, 12, near=24) & ~voted) | thin(_FAINT, 2, near=3)
        residue = product & _connected_to_border(~product | residue)
        outer = _dilate(~product, 2 * self.scale) & self._inside
        objects, _ = _label(product)
        strips, count = _label(residue)
        for index in range(1, count + 1):
            strip = strips == index
            whole = objects == objects[strip][0]
            edge = self._distance[strip & outer]
            # Un suelo se desvanece; una pieza blanca acaba en un escalón. Y en un
            # accesorio pequeño, lo claro es el accesorio.
            if strip.sum() < 0.1 * whole.sum() and (not len(edge) or np.median(edge) <= _FAINT):
                product = product & ~strip
        return product

    def rebuild(self, main: np.ndarray, second: np.ndarray, boosted: np.ndarray) -> np.ndarray | None:
        product = (main | second) & (self._inside | boosted)
        shadow = np.zeros_like(main)
        for piece in self._pieces(product):
            if self._doubtful(piece, piece.mask & ~boosted):
                return None
            if piece.kind == "lost":
                product = product | piece.mask
            elif piece.kind == "shadow":
                shadow |= piece.mask
        shadow = _dilate(shadow, 3 * self.scale)
        # Blanco que se confunde con el fondo: solo lo ve la pasada oscurecida. Con
        # cuerpo, porque en el contorno recoge también ruido del JPEG.
        extra = boosted & ~product & ~shadow
        product = product | self._sizeable(_open(extra, 2 * self.scale))
        product = product | ~_connected_to_border(~product)  # motas interiores
        product = self._without_residue(product, main | second)
        return self._pierce(product, main, main | second | boosted)

    def _holes(self, main: np.ndarray, voted: np.ndarray) -> Iterator[np.ndarray]:
        yield from (piece.mask for piece in self._pieces(main) if piece.kind == "hole")
        # Fondo encerrado que ningún modelo da por producto. El contorno tiene que
        # contrastar: el blanco quemado de una caja también es liso, pero sin borde.
        flat = _open(self._inside & (self._distance <= _FLAT), self.scale)
        labels, count = _label(self._sizeable(flat & ~voted))
        for index in range(1, count + 1):
            hole = labels == index
            around = _dilate(hole, 3 * self.scale) & ~hole
            if np.percentile(self._distance[around], 80) >= 60:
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
        fades = inner is not None and edge <= 30 and inner >= 1.8 * edge  # sombra más marcada
        return _Piece(piece, "shadow" if (edge <= 12 and grows) or fades else "lost", pale)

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


def _filter_max(values: np.ndarray, radius: int) -> np.ndarray:
    """El mayor valor de alrededor."""
    return np.asarray(Image.fromarray(values.astype(np.uint8)).filter(ImageFilter.MaxFilter(2 * radius + 1)))


def _erode(mask: np.ndarray, radius: int) -> np.ndarray:
    return _filter(mask, ImageFilter.MinFilter, radius)


def _dilate(mask: np.ndarray, radius: int) -> np.ndarray:
    return _filter(mask, ImageFilter.MaxFilter, radius)


def _open(mask: np.ndarray, radius: int) -> np.ndarray:
    return _dilate(_erode(mask, radius), radius)


def _apart(mask: np.ndarray, other: np.ndarray) -> np.ndarray:
    """Los trozos de `mask` que no tocan `other`."""
    if not other.any():
        return mask
    labels, count = _label(mask)
    keep = np.ones(count + 1, dtype=bool)
    keep[labels[other]] = False
    keep[0] = False
    return keep[labels]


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
