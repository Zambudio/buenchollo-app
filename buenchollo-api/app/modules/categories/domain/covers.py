"""Reglas de la foto de portada de categorías y subcategorías (lógica pura).

Una categoría nunca se queda sin foto:

1. `manual`: la fija el administrador en el panel; nada automático la cambia.
2. Con chollos activos, la del chollo activo con más descuento (`deal`).
3. Sin chollos activos se conserva la última foto guardada.
4. Si nunca tuvo, la del último chollo publicado (activo o «Sin oferta») y, si
   tampoco hay, una imagen representativa buscada en Amazon (`amazon`).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

CoverSource = Literal["deal", "amazon", "manual"]

# Nombres de subcategoría que solos no dicen qué buscar («Varios», «Accesorios»):
# la búsqueda en Amazon les añade el nombre de la categoría madre.
_GENERIC_NAMES = {"varios", "accesorios", "otros"}


@dataclass(frozen=True)
class CoverState:
    id: str
    slug: str
    name: str
    parent_name: str | None
    cover_image_url: str | None
    cover_source: str | None


@dataclass(frozen=True)
class CoverUpdate:
    category_id: str
    image_url: str
    source: CoverSource


@dataclass(frozen=True)
class CoverPlan:
    updates: list[CoverUpdate]
    # Categorías sin foto ni chollos en su historial: hay que buscarles una.
    missing: list[CoverState]


def plan_covers(
    categories: list[CoverState],
    best_active: dict[str, str],
    latest_any: dict[str, str],
) -> CoverPlan:
    """Qué portadas cambiar a partir de las fotos de chollos de cada categoría.

    `best_active`: id → foto del chollo activo con más descuento.
    `latest_any`: id → foto del último chollo publicado (activo o sin oferta).
    """
    updates: list[CoverUpdate] = []
    missing: list[CoverState] = []
    for category in categories:
        if is_manual_cover(category.cover_image_url, category.cover_source):
            continue
        active_image = best_active.get(category.id)
        if active_image:
            if active_image != category.cover_image_url or category.cover_source != "deal":
                updates.append(CoverUpdate(category.id, active_image, "deal"))
            continue
        if category.cover_image_url:
            continue
        history_image = latest_any.get(category.id)
        if history_image:
            updates.append(CoverUpdate(category.id, history_image, "deal"))
        else:
            missing.append(category)
    return CoverPlan(updates=updates, missing=missing)


def is_manual_cover(cover_image_url: str | None, cover_source: str | None) -> bool:
    """La fijó el administrador: gana a cualquier foto de chollo hasta que se
    vuelve a «automática»."""
    return cover_source == "manual" and bool(cover_image_url)


def effective_cover(cover_image_url: str | None, cover_source: str | None, best_active: str | None) -> str | None:
    """Foto que se muestra ahora: la manual manda; si no, la del mejor chollo
    activo (aunque el refresco periódico aún no la haya guardado) y, si no hay
    chollos, la guardada."""
    if is_manual_cover(cover_image_url, cover_source):
        return cover_image_url
    return best_active or cover_image_url


def search_keywords(name: str, parent_name: str | None) -> list[str]:
    """Búsquedas a probar en Amazon, de la más precisa a la más amplia."""
    name = name.strip()
    if not parent_name:
        return [name]
    if name.lower() in _GENERIC_NAMES:
        return [f"{parent_name} {name}", parent_name]
    return [name, f"{name} {parent_name}"]
