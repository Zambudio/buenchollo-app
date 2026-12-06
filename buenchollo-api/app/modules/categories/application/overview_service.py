"""Caso de uso: resumen de categorías para la página «Categorías»."""

from __future__ import annotations

from typing import Protocol

from app.modules.categories.domain.overview import (
    CategoryOverview,
    CategoryRow,
    CategoryStats,
    OverviewDeal,
    build_overview,
)

# Mini vitrina de cada pasillo: sus tres mejores chollos.
TOP_DEALS_PER_CATEGORY = 3


class OverviewSource(Protocol):
    async def overview_rows(self) -> list[CategoryRow]: ...
    async def active_stats(self) -> dict[str, CategoryStats]: ...
    async def top_active_deals(self, per_category: int) -> list[OverviewDeal]: ...


class CategoryOverviewService:
    def __init__(self, repo: OverviewSource) -> None:
        self._repo = repo

    async def get(self) -> list[CategoryOverview]:
        categories = await self._repo.overview_rows()
        stats = await self._repo.active_stats()
        top_deals = await self._repo.top_active_deals(TOP_DEALS_PER_CATEGORY)
        return build_overview(categories, stats, top_deals)
