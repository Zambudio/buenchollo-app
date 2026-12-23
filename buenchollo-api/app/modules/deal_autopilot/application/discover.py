"""Busca chollos en Amazon y mantiene la cola de candidatos. No publica nada."""

import asyncio
import logging
from collections.abc import Sequence
from datetime import datetime, timedelta

from app.core.config import Settings
from app.modules.deal_autopilot.domain.brands import DEFAULT_BRANDS, BrandList
from app.modules.deal_autopilot.domain.identity import ProductIndex, ProductRef, display_title, title_keys
from app.modules.deal_autopilot.domain.models import MODE_OFF
from app.modules.deal_autopilot.domain.rhythm import MADRID
from app.modules.deal_autopilot.domain.rules import REPEATED, Offer, Rules, problems_of, score
from app.modules.deal_autopilot.domain.targets import Target, next_batch
from app.modules.deal_autopilot.infrastructure.amazon_search import AmazonPausedError, BudgetedAmazon
from app.modules.deal_autopilot.infrastructure.repository import AutopilotRepository, CategoryNode
from app.modules.products.application.preview_product_from_url import (
    ProductProviderBusyError,
    ProductProviderUnavailableError,
)

logger = logging.getLogger(__name__)

RESULTS_PER_PAGE = 10
# Consultas de producto padre por pasada (10 ASIN cada una) para lo ya publicado.
PARENT_CALLS = 3
MAX_CONSECUTIVE_ERRORS = 2


def ref_of(offer: Offer) -> ProductRef:
    return ProductRef(offer.asin, offer.parent_asin, tuple(title_keys(offer.brand, offer.raw_title)))


def candidate_values(offer: Offer, target: Target, family: str, points: float) -> dict:
    return {
        "asin": offer.asin,
        "parent_asin": offer.parent_asin,
        "title": display_title(offer.raw_title),
        "raw_title": offer.raw_title,
        "title_keys": title_keys(offer.brand, offer.raw_title),
        "brand": offer.brand[:100],
        "target": target.key,
        "family": family,
        "price": offer.price,
        "previous_price": offer.previous_price,
        "discount_pct": round(offer.discount or 0),
        "basis_type": offer.basis_type or None,
        "score": points,
        "seller_id": offer.seller_id,
    }


def root_slugs(nodes: Sequence[CategoryNode]) -> dict[str, str]:
    """Subcategoría → categoría raíz (slugs)."""
    by_id = {node.id: node for node in nodes}
    return {
        node.slug: by_id[node.parent_id].slug if node.parent_id in by_id else node.slug
        for node in nodes
    }


async def learn_parents(repo: AutopilotRepository, amazon: BudgetedAmazon, now: datetime, repeat: timedelta,
                        calls: int = PARENT_CALLS) -> None:
    """Producto padre de lo programado o publicado: sin él, otra talla o color
    solo se reconocería por el título."""
    for _ in range(calls):
        missing = await repo.taken_without_parent(now, repeat, RESULTS_PER_PAGE)
        if not missing:
            return
        await repo.save_parents(await amazon.parents(missing, now), missing)
        await repo.commit()


class DiscoverDeals:
    def __init__(self, repo: AutopilotRepository, amazon: BudgetedAmazon, settings: Settings):
        self.repo = repo
        self.amazon = amazon
        self.settings = settings
        self.rules = Rules.from_settings(settings)
        self.repeat = timedelta(days=settings.autopilot_repeat_days)

    async def run(self, now: datetime) -> str:
        state = await self.repo.state(with_brands=True)
        if state is None or state.mode == MODE_OFF:
            return "apagado"
        brands = BrandList.parse(state.brands or DEFAULT_BRANDS)
        # El cursor avanza antes de buscar: una búsqueda que falle no frena el resto.
        batch, cursor = next_batch(state.target_cursor, self.settings.autopilot_targets_per_run)
        await self.repo.update_state(target_cursor=cursor)
        await self.repo.commit()

        found = searched = errors = 0
        try:
            await learn_parents(self.repo, self.amazon, now, self.repeat)
            taken = await self.repo.taken_products(now, self.repeat)
            families = root_slugs(await self.repo.categories())
            for target in batch:
                if target.subcategory not in families:
                    logger.warning("Búsqueda %s: la categoría %s no existe en la web", target.key, target.subcategory)
                    continue
                if await self.repo.mode() == MODE_OFF:
                    break
                try:
                    found += await self._search(target, families[target.subcategory], brands, taken, now)
                    searched, errors = searched + 1, 0
                except ProductProviderBusyError as exc:
                    if exc.rate_limited or (errors := errors + 1) >= MAX_CONSECUTIVE_ERRORS:
                        raise
        except AmazonPausedError as exc:
            logger.info("Búsqueda de chollos en pausa: %s", exc)
        except ProductProviderUnavailableError as exc:
            await self.repo.rollback()
            logger.warning("Búsqueda de chollos interrumpida: %s", exc)
            await self.repo.update_state(last_failure=f"Búsqueda en Amazon: {exc}"[:300], last_failure_at=now)
        if searched:
            await self.repo.update_state(last_discovery_at=now)
            await self.repo.look_again()
        if now.astimezone(MADRID).hour == self.settings.autopilot_start_hour:
            await self.repo.prune(now)
        await self.repo.commit()
        return f"{searched} búsquedas, {found} candidatos"

    async def _search(self, target: Target, family: str, brands: BrandList, taken: ProductIndex, now: datetime) -> int:
        found = 0
        for page in range(1, self.settings.autopilot_pages_per_target + 1):
            offers = await self.amazon.search(target, page, self.rules, now)
            found += await self._store(offers, target, family, brands, taken, now)
            await self.repo.commit()
            if len(offers) < RESULTS_PER_PAGE:
                break
        return found

    async def _store(self, offers: list[Offer], target: Target, family: str, brands: BrandList, taken: ProductIndex,
                     now: datetime) -> int:
        today = now.astimezone(MADRID).date()
        asins = [o.asin for o in offers]
        stats = await self.repo.price_stats({o.asin: o.price for o in offers}, today)
        seen = await self.repo.seen_prices(asins, today)
        found = 0
        for offer in offers:
            history = stats.get(offer.asin)
            problems = problems_of(offer, target, self.rules, brands, history, now, seen.get(offer.asin))
            if ref_of(offer) in taken:
                problems.append(REPEATED)
            await self.repo.record_seen(offer, problems, today)
            if problems:
                await self.repo.discard_ready([offer.asin], problems[0])
                continue
            found += 1
            await self.repo.upsert_candidate(
                candidate_values(offer, target, family, score(offer, target, brands, history)), now
            )
        return found


async def _run(settings: Settings) -> None:
    from app.core.jobs import job_session
    from app.modules.deal_autopilot.application.factory import build_discovery
    from datetime import timezone

    async with job_session(settings) as session:
        try:
            summary = await build_discovery(session, settings).run(datetime.now(timezone.utc))
            if summary != "apagado":
                logger.info("Publicación automática: %s", summary)
        except Exception:
            await session.rollback()
            logger.exception("Fallo buscando chollos")


def run_autopilot_discovery(settings: Settings) -> None:
    if settings.database_url:
        asyncio.run(_run(settings))
