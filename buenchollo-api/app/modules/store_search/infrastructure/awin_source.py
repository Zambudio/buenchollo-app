"""Catálogos de Awin que ya se descargan cada día (hoy, Coolmod)."""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from datetime import datetime, timedelta, timezone

from app.modules.affiliates.domain.models import MEMBERSHIP_JOINED, NETWORK_AWIN, AffiliateProgram
from app.modules.affiliates.domain.offers import is_network_tracking_url
from app.modules.affiliates.infrastructure.repository import AffiliateRepository
from app.modules.deal_autopilot.domain.rules import is_accessory
from app.modules.deals.domain.text_search import correctable_words, suggest_corrections, term_patterns
from app.modules.store_search.domain import ports
from app.modules.store_search.domain.matching import Article, matching_articles
from app.modules.store_search.domain.ports import StoreOffer, StoreResult

MAX_OFFERS = 12
_MAX_CANDIDATES = 200
# Awin publica el catálogo una vez al día: con más de tres sin renovarse, el precio ya no vale.
MAX_CATALOG_AGE = timedelta(hours=72)
# El catálogo no dice «móvil» en el título: la pista está en su categoría.
_CATEGORY_WORDS = {
    "movil": "smartphone", "moviles": "smartphone", "telefono": "smartphone", "cascos": "auriculares",
    "reloj": "smartwatch", "tele": "televisor", "television": "televisor", "tv": "televisor",
}


class AwinCatalogSource:
    def __init__(
        self,
        advertiser_id: str,
        open_session: Callable[[], AbstractAsyncContextManager],
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        self.key = f"awin-{advertiser_id}"
        self.name = "Otra tienda"
        self._advertiser_id = advertiser_id
        self._open_session = open_session
        self._clock = clock

    async def search(self, query: str) -> StoreResult:
        async with self._open_session() as session:
            repo = AffiliateRepository(session)
            program = await repo.program_by_advertiser(NETWORK_AWIN, self._advertiser_id)
            if program is None or not program.enabled or program.membership_status != MEMBERSHIP_JOINED:
                return StoreResult(self.key, self.name, ports.UNAVAILABLE)
            self.name = program.name
            updated_after = self._clock() - MAX_CATALOG_AGE
            updated_at = await repo.feed_updated_at(program)
            if updated_at is None or updated_at < updated_after:
                return StoreResult(self.key, self.name, ports.UNAVAILABLE)
            offers = await self._offers(repo, program, _in_catalog_words(query), updated_after)
        return StoreResult(self.key, self.name, ports.OK if offers else ports.EMPTY, updated_at, offers)

    async def _offers(
        self, repo: AffiliateRepository, program: AffiliateProgram, query: str, updated_after: datetime
    ) -> list[StoreOffer]:
        async def find(corrections: dict[str, list[str]] | None = None) -> list[StoreOffer]:
            rows = await repo.search_feed(
                program, term_patterns(query, corrections), updated_after=updated_after, limit=_MAX_CANDIDATES
            )
            articles = [Article(r.title, r.brand or "", r.category or "") for r in rows]
            accepted = set(map(id, matching_articles(query, articles, corrections)))
            return [
                _offer(row) for row, article in zip(rows, articles)
                if id(article) in accepted and is_network_tracking_url(row.tracking_url)
            ][:MAX_OFFERS]

        offers = await find()
        words = correctable_words(query)
        if offers or not words:
            return offers
        corrections = suggest_corrections(query, await repo.feed_words(program, words))
        return await find(corrections) if corrections else []


def _in_catalog_words(query: str) -> str:
    if is_accessory(query):
        return query  # «funda móvil» no busca móviles
    return " ".join(_CATEGORY_WORDS.get(word, word) for word in query.split())


def _offer(row) -> StoreOffer:
    return StoreOffer(
        title=row.title,
        url=row.tracking_url,
        price=row.price,
        in_stock=row.in_stock,
        refurbished=(row.condition or "").lower() not in ("", "new"),
    )
