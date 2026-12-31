"""Resumen de categorías para la página «Categorías» (lógica pura).

Una sola respuesta con lo que pinta cada pasillo: foto, chollos activos, mayor
descuento, sus mejores chollos y la jerarquía (las subcategorías llevan
`parent_id`). Sustituye a descargar 50 chollos para sacar las portadas.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.modules.categories.domain.covers import effective_cover, is_manual_cover


@dataclass(frozen=True)
class OverviewDeal:
    category_id: str
    title: str
    slug: str
    image_url: str | None
    current_price: float | None
    previous_price: float | None
    discount_percentage: int | None
    store_name: str | None
    price_reference_type: str | None = None


@dataclass(frozen=True)
class CategoryStats:
    active_count: int
    max_discount: int | None
    # Con las fichas «Sin oferta»: todo lo que lista la categoría.
    catalog_count: int = 0


@dataclass(frozen=True)
class CategoryRow:
    id: str
    name: str
    slug: str
    parent_id: str | None
    display_order: int
    description: str | None
    cover_image_url: str | None
    cover_source: str | None
    icon: str | None = None


@dataclass
class CategoryOverview:
    id: str
    name: str
    slug: str
    parent_id: str | None
    display_order: int
    intro: str | None
    cover_image_url: str | None
    active_count: int
    max_discount: int | None
    catalog_count: int = 0
    top_deals: list[OverviewDeal] = field(default_factory=list)
    # La web la pone delante del abanico de chollos para que se vea siempre.
    cover_is_manual: bool = False
    # Icono del menú lateral, que también se ordena con este resumen.
    icon: str | None = None


def build_overview(
    categories: list[CategoryRow],
    stats: dict[str, CategoryStats],
    top_deals: list[OverviewDeal],
) -> list[CategoryOverview]:
    """Une categorías, contadores y mejores chollos (`top_deals` ya viene
    ordenado por descuento dentro de cada categoría)."""
    deals_by_category: dict[str, list[OverviewDeal]] = {}
    for deal in top_deals:
        deals_by_category.setdefault(deal.category_id, []).append(deal)

    result: list[CategoryOverview] = []
    for category in categories:
        deals = deals_by_category.get(category.id, [])
        category_stats = stats.get(category.id, CategoryStats(0, None))
        best_image = next((deal.image_url for deal in deals if deal.image_url), None)
        result.append(
            CategoryOverview(
                id=category.id,
                name=category.name,
                slug=category.slug,
                parent_id=category.parent_id,
                display_order=category.display_order,
                intro=(category.description or "").strip() or None,
                cover_image_url=effective_cover(category.cover_image_url, category.cover_source, best_image),
                active_count=category_stats.active_count,
                max_discount=category_stats.max_discount,
                catalog_count=category_stats.catalog_count,
                top_deals=deals,
                cover_is_manual=is_manual_cover(category.cover_image_url, category.cover_source),
                icon=category.icon,
            )
        )
    return result
