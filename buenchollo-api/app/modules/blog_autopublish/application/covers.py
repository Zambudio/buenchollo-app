"""Piezas comunes de las portadas ilustradas: las usan el montaje de un artículo nuevo
y la regeneración de las de los publicados."""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from app.modules.blog_autopublish.domain.cover_style import kind_of
from app.modules.blog_autopublish.domain.ports import CoverBrief, GeneratedCover, ImageStore
from app.modules.blog_autopublish.infrastructure.cover_job import safe_name

# La cuadrícula del blog tiene tres columnas: con esto, una fila no repite variante.
NEIGHBOUR_KINDS = 2
# Cuántas portadas anteriores se le cuentan a la IA para que no repita escena.
RECENT_COVERS = 5


@dataclass(frozen=True)
class RecentCover:
    kind: str | None  # `None`: portada anterior a las ilustradas o puesta a mano
    alt: str | None


def recent_cover(url: str | None, alt: str | None) -> RecentCover:
    return RecentCover(kind_of(url), alt)


def make_brief(
    title: str, slug: str, excerpt: str | None, products: Sequence[str], photos: Iterable[bytes],
    recent: Sequence[RecentCover],
) -> CoverBrief:
    """`recent`: de la más cercana a la más lejana."""
    return CoverBrief(
        title=title,
        slug=slug,
        context=f"{excerpt or ''}\nProductos que compara: {', '.join(products)}".strip(),
        photos=tuple(photos),
        recent_alts=tuple(cover.alt for cover in recent[:RECENT_COVERS] if cover.kind and cover.alt),
        recent_kinds=tuple(cover.kind for cover in recent[:NEIGHBOUR_KINDS] if cover.kind),
    )


def cover_path(slug: str, kind: str, image: bytes) -> str:
    """El nombre lleva la variante (`kind_of` la lee) y el hash de la imagen: otra imagen es
    otra URL (tienen un año de caché) y repetir la subida da la misma."""
    return f"autopublish/{safe_name(slug)}/portada-{kind}-{hashlib.sha256(image).hexdigest()[:16]}.webp"


def upload_cover(store: ImageStore, slug: str, cover: GeneratedCover) -> str:
    return store.upload(cover_path(slug, cover.kind, cover.image), cover.image, "image/webp")
