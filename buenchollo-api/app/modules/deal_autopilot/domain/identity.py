"""Qué se considera «el mismo producto»: mismo ASIN, mismo ASIN padre (tallas y
colores lo comparten) o, si falta el padre, mismo título sin talla ni color.

Ante la duda es el mismo: mejor perder una publicación que repetirla."""

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass

_TITLE_SPLIT = re.compile(r"(?:,\s+|\s+-\s+|\s+–\s+|\s+—\s+|\s+_\s+|\s+\|\s+|\|)")
_LABELLED = re.compile(r"\b(?:talla|size|color|colour|colores)\b\s*:.*$")
# Tamaños de caja de reloj: variantes del mismo modelo.
_WATCH_SIZE = re.compile(r"\b(?:3[6-9]|4\d)\s?mm\b")
_COLOURS = frozenset(
    """
    negro negra negros negras blanco blanca blancos blancas gris grises azul azules rojo roja rojos rojas verde
    verdes rosa amarillo amarilla naranja morado morada violeta marron beige crema dorado dorada plateado plateada plata
    oro grafito titanio medianoche lavanda turquesa celeste marino
    black white grey gray blue red green pink yellow orange purple brown silver gold graphite titanium midnight
    lavender navy
    """.split()
)
_STOPWORDS = frozenset("de del con para por y e o en la el los las un una color".split())
MAX_TITLE = 120
_UNITS = {"dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6}
_COUNT = r"(\d{1,2}|dos|tres|cuatro|cinco|seis)"
# Un tramo que no diga nada más: «Paquete de 3», «(2-Pack)». Ni «4 unidades» (¿de
# qué?), ni «pack de 3 cuchillas», ni «hasta 50 unidades».
_PACK = re.compile(rf"(?:pack|paquete|lote) de {_COUNT}|(\d{{1,2}})[- ]?pack")
_PACK_SPLIT = re.compile(r"[,|;()\[\]]|\s[-–—_]\s")
# El producto lleva algo más y no se sabe de qué son las unidades.
_BUNDLE = re.compile(r"\s\+\s|\b(?:con|incluye|incluido|incluidos|incluidas|y|mas|kit|set)\b")
MIN_TITLE_WORDS = 4


def _plain(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(c))


def _words(text: str) -> list[str]:
    text = _WATCH_SIZE.sub(" ", _LABELLED.sub(" ", _plain(text)))
    text = re.sub(r"(?<=\d)[.,](?=\d)", "_", text)
    # «128 GB» y «128GB», una sola palabra.
    text = re.sub(r"\b(\d+)\s+(gb|tb|w|hz|mah|pulgadas)\b", r"\1\2", text)
    return [w for w in re.split(r"[^a-z0-9_]+", text) if w and w not in _COLOURS and w not in _STOPWORDS]


def title_key(brand: str, title: str) -> str:
    """Marca + palabras del título en orden fijo. Vacía si el título es demasiado
    genérico («Auriculares inalámbricos») para identificar un producto."""
    brand_words = set(_words(brand))
    words = [w for w in _words(title) if w not in brand_words]
    if not (any(any(c.isdigit() for c in w) for w in words) and len(words) >= 2) and len(words) < 3:
        return ""
    return f"{' '.join(sorted(brand_words))}|{' '.join(sorted(set(words)))}"


def pack_units(raw: str) -> int | None:
    """Unidades de un pack, solo si el título lo dice justo detrás del nombre del
    producto y sin nada más. Ante la duda, None: mejor que falte a que mienta."""
    parts = [p for p in (p.strip() for p in _PACK_SPLIT.split(_plain(raw or ""))) if p]
    counts = [match for match in map(_PACK.fullmatch, parts) if match]
    if len(parts) < 2 or len(counts) != 1 or counts[0].string != parts[1] or _BUNDLE.search(parts[0]):
        return None
    value = counts[0].group(1) or counts[0].group(2)
    units = _UNITS.get(value) or int(value)
    return units if units >= 2 else None


def display_title(raw: str) -> str:
    """El título corto, que en un pack seguro dice cuántas unidades son."""
    title, units = _short_title(raw), pack_units(raw)
    if units is None or pack_units(title) == units:
        return title
    suffix = f", pack de {units}"
    if len(title) + len(suffix) > MAX_TITLE:
        title = title[: MAX_TITLE - len(suffix) - 1].rsplit(" ", 1)[0].rstrip(",;:…") + "…"
    return title + suffix


def _short_title(raw: str) -> str:
    """Título corto a partir del de Amazon, que llega relleno de palabras clave:
    el primer tramo y, si se queda en nada («ASUS TUF Gaming»), los siguientes."""
    parts = [p.strip() for p in _TITLE_SPLIT.split(raw or "") if p.strip()]
    title = ""
    for part in parts:
        candidate = f"{title}, {part}" if title else part
        if title and (len(title.split()) >= MIN_TITLE_WORDS or len(candidate) > MAX_TITLE):
            break
        title = candidate
    if len(title) > MAX_TITLE:
        title = title[: MAX_TITLE - 1].rsplit(" ", 1)[0].rstrip(",;:") + "…"
    elif title.count("(") > title.count(")"):
        title += ")"  # el corte cayó dentro de un paréntesis: «Juego (Switch 2, código)»
    return title


def title_keys(brand: str, raw_title: str) -> list[str]:
    """Claves del título corto y del primer tramo: el dueño suele dejar uno de los dos."""
    first = _TITLE_SPLIT.split(raw_title or "")[0]
    keys = {title_key(brand, first), title_key(brand, _short_title(raw_title))}
    return sorted(k for k in keys if k)


@dataclass(frozen=True)
class ProductRef:
    asin: str
    parent_asin: str | None = None
    title_keys: tuple[str, ...] = ()


class ProductIndex:
    """Conjunto de productos ya usados, para preguntar por variantes."""

    def __init__(self, refs: Iterable[ProductRef] = ()):
        self._asins: set[str] = set()
        self._parents: set[str] = set()
        self._keys: set[str] = set()
        for ref in refs:
            self.add(ref)

    def add(self, ref: ProductRef) -> None:
        self._asins.add(ref.asin)
        if ref.parent_asin:
            self._parents.add(ref.parent_asin)
        self._keys.update(ref.title_keys)

    def __contains__(self, ref: ProductRef) -> bool:
        return (
            ref.asin in self._asins
            or bool(ref.parent_asin and (ref.parent_asin in self._parents or ref.parent_asin in self._asins))
            or ref.asin in self._parents
            or any(key in self._keys for key in ref.title_keys)
        )
