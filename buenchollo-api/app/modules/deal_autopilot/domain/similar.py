"""Qué son dos chollos «casi iguales»: misma marca y mismo tipo de producto (dos
monitores Lenovo, dos auriculares JBL), aunque sean modelos distintos.

El tipo es la subcategoría de la web, que tienen todos los chollos del dueño. Si no
dice qué es el producto («Varios», «Accesorios») o falta la marca, no se adivina:
esos dos no se consideran casi iguales."""

import re
from dataclasses import dataclass

from app.modules.deal_autopilot.domain.brands import brand_key
from app.modules.deal_autopilot.domain.targets import BY_KEY

# Subcategorías de la web que se reparten el mismo tipo de producto.
_SAME_TYPE = {
    "auriculares": "auriculares-bluetooth",
    "televisores": "smart-tv",
    "nas-7a7r": "nas",
}
# Marcas de una misma casa que se escriben de varias formas. Solo estas: lo que no
# esté aquí ni empiece igual cuenta como otra marca.
_SAME_HOUSE = {
    "wdblack": "wd",
    "westerndigital": "wd",
    "poco": "xiaomi",
    "redmi": "xiaomi",
    "soundcore": "anker",
}
# Cajones de sastre: compartirlos no dice nada del producto.
_VAGUE = re.compile(r"^(?:varios|accesorios)\b")


def product_types(subcategory: str | None, target_key: str | None = None) -> frozenset[str]:
    """Tipos de un producto según su subcategoría y, si salió de una búsqueda
    automática, según esa búsqueda. Vacío si no se sabe."""
    target = BY_KEY.get(target_key or "")
    found = set()
    for slug in (subcategory, target and target.subcategory):
        if slug and not _VAGUE.match(slug):
            found.add(_SAME_TYPE.get(slug, slug))
        elif slug and target and slug == target.subcategory:
            found.add(target.key)  # «Varios», pero se buscó «robot aspirador»
    return frozenset(found)


def _brand_words(brand: str | None) -> list[str]:
    words = [key for word in (brand or "").split() if (key := brand_key(word))]
    for size in range(len(words), 0, -1):
        if house := _SAME_HOUSE.get("".join(words[:size])):
            return [house, *words[size:]]
    return words


def same_brand(one: str | None, other: str | None) -> bool:
    """«Logitech» y «Logitech G» son la misma: una empieza por la otra. Y también
    las de una misma casa («POCO» y «Xiaomi»)."""
    keys = brand_key(one or ""), brand_key(other or "")
    if not all(keys):
        return False
    if keys[0] == keys[1]:
        return True
    short, long = sorted((_brand_words(one), _brand_words(other)), key=len)
    return long[: len(short)] == short


@dataclass(frozen=True)
class Kind:
    brand: str | None
    types: frozenset[str]

    def like(self, other: "Kind") -> bool:
        return bool(self.types & other.types) and same_brand(self.brand, other.brand)
