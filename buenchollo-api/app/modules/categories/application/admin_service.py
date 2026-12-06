"""Caso de uso: edición de una categoría desde el panel (intro y portada)."""

from __future__ import annotations

from typing import Protocol

from app.modules.categories.application.cover_service import CategoryCoverService
from app.modules.categories.domain.exceptions import CategoryNotFound
from app.modules.categories.domain.models import Category


class CategoryStore(Protocol):
    async def get_by_id(self, category_id: str) -> Category | None: ...
    async def set_cover(self, category_id: str, image_url: str | None, source: str | None) -> None: ...


class CategoryAdminService:
    def __init__(self, repo: CategoryStore, covers: CategoryCoverService) -> None:
        self._repo = repo
        self._covers = covers

    async def update(
        self,
        category_id: str,
        *,
        description: str | None = None,
        cover_image_url: str | None = None,
        cover_mode: str | None = None,
        fields: set[str],
    ) -> Category:
        category = await self._repo.get_by_id(category_id)
        if not category:
            raise CategoryNotFound()
        if "description" in fields:
            category.description = (description or "").strip() or None
        if cover_image_url:
            await self._repo.set_cover(category_id, cover_image_url, "manual")
        elif cover_mode == "auto":
            # Sin el candado manual, el refresco vuelve a elegir la foto ya mismo
            # (la manual se conserva solo si no hay ninguna otra disponible).
            await self._repo.set_cover(category_id, category.cover_image_url, None)
            await self._covers.refresh()
        return category
