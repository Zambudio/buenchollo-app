"""Buscador de chollos (ADR-030): coincidencia exacta y, solo si el catálogo
visible no tiene ninguna, corrección de erratas."""

from collections.abc import Callable
from dataclasses import dataclass

from app.modules.deals.domain.models import Deal
from app.modules.deals.domain.text_search import correctable_words, suggest_corrections
from app.modules.deals.infrastructure.repository import DealRepository

_LONGEST_TOLERANCE = 2


@dataclass(frozen=True)
class DealPage:
    items: list[Deal]
    page: int
    total: int
    total_pages: int


async def _correct(repo: DealRepository, search: str) -> dict[str, list[str]] | None:
    """Correcciones que sí dan resultado; {} si el texto ya existe tal cual (lo
    ocultan los filtros) y None si no hay nada parecido en el catálogo."""
    if await repo.text_exists(search):
        return {}
    words = correctable_words(search)
    if not words:
        return None
    lengths = [len(word) for word in words]
    vocabulary = await repo.visible_words(min(lengths) - _LONGEST_TOLERANCE, max(lengths) + _LONGEST_TOLERANCE)
    corrections = suggest_corrections(search, vocabulary)
    if corrections and await repo.text_exists(search, corrections):
        return corrections
    return None


async def find_deals(repo: DealRepository, **query) -> list[Deal]:
    items = await repo.search_active(**query)
    search = (query.get("search") or "").strip()
    if items or not search:
        return items
    corrections = await _correct(repo, search)
    return await repo.search_active(**query, corrections=corrections) if corrections else items


async def find_deals_page(
    repo: DealRepository,
    on_missed: Callable[[str], None] | None,
    filters: dict,
    *,
    sort: str,
    page: int,
    page_size: int,
) -> DealPage:
    """`on_missed` recibe el texto que no existe en el catálogo: solo en la
    primera página y sin filtros, para no contar dos veces la misma búsqueda."""
    total = await repo.count_active(**filters)
    search = (filters.get("search") or "").strip()
    if not total and search:
        corrections = await _correct(repo, search)
        if corrections:
            filters = {**filters, "corrections": corrections}
            total = await repo.count_active(**filters)
        elif corrections is None and on_missed and page == 1 and not _has_other_filters(filters):
            on_missed(search)

    total_pages = max(1, (total + page_size - 1) // page_size)
    current_page = min(page, total_pages)
    items = await repo.search_active(**filters, sort=sort, limit=page_size, offset=(current_page - 1) * page_size)
    return DealPage(items=items, page=current_page, total=total, total_pages=total_pages)


def _has_other_filters(filters: dict) -> bool:
    return any(value is not None for key, value in filters.items() if key not in ("search", "include_expired"))
