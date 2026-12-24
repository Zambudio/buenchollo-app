"""Caso de uso: mantener la foto de portada de cada categoría y subcategoría.

Lo ejecuta el scheduler cada hora y el panel bajo demanda. Las reglas están en
`domain/covers.py`; aquí solo se orquestan el repositorio, la búsqueda de una
imagen representativa en Amazon y su subida a Storage.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Protocol

from app.modules.categories.domain.covers import CoverState, plan_covers, search_keywords

logger = logging.getLogger(__name__)

# La API de Amazon admite ~1 petición por segundo: pausa entre búsquedas.
AMAZON_PAUSE_SECONDS = 1.2


class CoverRepository(Protocol):
    async def cover_states(self) -> list[CoverState]: ...
    async def best_active_images(self) -> dict[str, str]: ...
    async def latest_deal_images(self) -> dict[str, str]: ...
    async def set_auto_cover(self, category_id: str, image_url: str, source: str) -> bool: ...


class ProductImageFinder(Protocol):
    def search_image_url(self, keywords: str) -> str | None: ...


class CoverImageStore(Protocol):
    def store(self, slug: str, image_url: str) -> str | None: ...


@dataclass(frozen=True)
class CoverRefreshResult:
    from_deals: int
    from_amazon: int
    still_missing: list[str]


class CategoryCoverService:
    def __init__(
        self,
        repo: CoverRepository,
        finder: ProductImageFinder | None = None,
        store: CoverImageStore | None = None,
        pause_seconds: float = AMAZON_PAUSE_SECONDS,
    ) -> None:
        self._repo = repo
        self._finder = finder
        self._store = store
        self._pause = pause_seconds
        self._searches = 0

    async def refresh(self, save: Callable[[], Awaitable[None]] | None = None) -> CoverRefreshResult:
        """`save` (el commit de la sesión) se llama antes de cada espera a Amazon, para
        no dejar bloqueadas las categorías ya cambiadas ni ocupada la conexión."""
        plan = plan_covers(
            await self._repo.cover_states(),
            await self._repo.best_active_images(),
            await self._repo.latest_deal_images(),
        )
        from_deals = 0
        for update in plan.updates:
            if await self._repo.set_auto_cover(update.category_id, update.image_url, update.source):
                from_deals += 1
        if save is not None:
            await save()

        from_amazon = 0
        still_missing: list[str] = []
        for category in plan.missing:
            image = await self._find_and_store(category)
            if image and await self._repo.set_auto_cover(category.id, image, "amazon"):
                from_amazon += 1
                if save is not None:
                    await save()
            elif not image:
                still_missing.append(category.slug)
        if still_missing:
            logger.warning("Categorías sin foto tras el refresco: %s", ", ".join(still_missing))
        return CoverRefreshResult(from_deals, from_amazon, still_missing)

    async def _find_and_store(self, category: CoverState) -> str | None:
        if not self._finder or not self._store:
            return None
        for keywords in search_keywords(category.name, category.parent_name):
            if self._searches:
                await asyncio.sleep(self._pause)
            self._searches += 1
            try:
                found = await asyncio.to_thread(self._finder.search_image_url, keywords)
                if not found:
                    continue
                stored = await asyncio.to_thread(self._store.store, category.slug, found)
            except Exception:
                logger.exception("No se pudo obtener la foto de la categoría %s", category.slug)
                return None
            if stored:
                return stored
        return None
