"""Catálogos de Awin que ya se descargan cada día."""

import asyncio
import re
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from app.core.text import normalize
from app.modules.affiliates.domain.models import MEMBERSHIP_JOINED, NETWORK_AWIN, AffiliateProgram
from app.modules.affiliates.domain.offers import is_network_tracking_url, parse_money
from app.modules.affiliates.infrastructure.repository import AffiliateRepository
from app.modules.deal_autopilot.domain.rules import is_accessory
from app.modules.deals.domain.text_search import correctable_words, suggest_corrections
from app.modules.store_search.domain import ports
from app.modules.store_search.domain.matching import (
    CONSOLE_MIN_PRICE,
    Article,
    is_console,
    is_generic,
    is_main_product,
    is_refurbished,
    main_product_pattern,
    matching_articles,
    names_console,
    search_terms,
)
from app.modules.store_search.domain.ports import StoreOffer, StoreResult

MAX_OFFERS = 12
_ROWS_PER_READ = 200
# Una búsqueda con miles de artículos que no valen no puede ocupar la base de datos.
_MAX_READS = 10
# Consultas a la vez por proceso, entre todos los catálogos: el resto de la web comparte las conexiones.
MAX_CONCURRENT = 2
# Awin publica el catálogo una vez al día: con más de tres sin renovarse, el precio ya no vale.
MAX_CATALOG_AGE = timedelta(hours=72)
# El catálogo cambia una vez al día: repetir una búsqueda no puede volver a gastar transferencia (ADR-028).
CACHE_TTL = timedelta(minutes=15)
MAX_CACHED = 200
# El catálogo no dice «móvil» en el título: la pista está en su categoría.
_CATEGORY_WORDS = {
    "movil": "smartphone", "moviles": "smartphone", "telefono": "smartphone", "cascos": "auriculares",
    "reloj": "smartwatch", "tele": "televisor", "television": "televisor", "tv": "televisor",
}
# Samsung no traduce las correas («Sport Band») ni las clasifica: solo lo dice su dirección.
_ACCESSORY_URL = re.compile(r"/(?:[a-z]+-)*accessories/")
# Seguros y lotes retirados que llevan a la portada: ahí no se compra ese artículo.
_HOME_PAGE = re.compile(r"https://[^/]+/?(?:[a-z]{2}/?)?")


class _Running:
    """Una lectura en curso y cuántas peticiones la esperan."""

    def __init__(self, task: asyncio.Task[StoreResult]) -> None:
        self.task = task
        self.waiting = 0


class AwinCatalogSource:
    def __init__(
        self,
        advertiser_id: str,
        open_session: Callable[[], AbstractAsyncContextManager],
        slots: asyncio.Semaphore,
        *,
        unconfirmed: bool = False,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        self.key = f"awin-{advertiser_id}"
        self.name = "Otra tienda"
        self.unconfirmed = unconfirmed
        self._advertiser_id = advertiser_id
        self._open_session = open_session
        self._clock = clock
        self._slots = slots
        self._cache: dict[str, tuple[datetime, StoreResult]] = {}
        self._running: dict[str, _Running] = {}

    async def search(self, query: str) -> StoreResult:
        """Las peticiones iguales comparten lectura. Si se van todas, se corta: no puede seguir
        ocupando uno de los pocos huecos."""
        expires, cached = self._cache.get(query, (None, None))
        if cached and self._clock() < expires:
            return cached
        running = self._running.get(query)
        if running is None:
            running = self._running[query] = _Running(asyncio.create_task(self._search_and_keep(query)))
        running.waiting += 1
        try:
            return await asyncio.shield(running.task)
        finally:
            running.waiting -= 1
            if not running.waiting:
                del self._running[query]
                running.task.cancel()

    async def _search_and_keep(self, query: str) -> StoreResult:
        result = await self._search(query)
        if result.status != ports.UNAVAILABLE:
            # Cada precio va con su hora, así que lo guardado no la falsea; pero tampoco puede pasar de la edad máxima.
            hours = [result.updated_at, *(offer.updated_at for offer in result.offers)]
            self._cache.pop(query, None)
            if len(self._cache) >= MAX_CACHED:
                del self._cache[next(iter(self._cache))]
            self._cache[query] = (min(self._clock() + CACHE_TTL, min(hours) + MAX_CATALOG_AGE), result)
        return result

    async def _search(self, query: str) -> StoreResult:
        async with self._slots, self._open_session() as session:
            repo = AffiliateRepository(session)
            program = await repo.program_by_advertiser(NETWORK_AWIN, self._advertiser_id)
            if program is None or not program.enabled or program.membership_status != MEMBERSHIP_JOINED:
                return StoreResult(self.key, self.name, ports.UNAVAILABLE)
            self.name = program.name
            updated_after = self._clock() - MAX_CATALOG_AGE
            updated_at = await repo.feed_updated_at(program)
            if updated_at is None or updated_at < updated_after:
                return StoreResult(self.key, self.name, ports.UNAVAILABLE)
            offers, complete = await self._offers(repo, program, _in_catalog_words(query), updated_after)
        status = ports.OK if offers else ports.EMPTY if complete else ports.INCOMPLETE
        return StoreResult(self.key, self.name, status, updated_at, offers)

    async def _offers(
        self, repo: AffiliateRepository, program: AffiliateProgram, query: str, updated_after: datetime
    ) -> tuple[list[StoreOffer], bool]:
        """Las ofertas y si se ha podido mirar todo el catálogo."""
        complete = True
        # En un marketplace la categoría la elige cada vendedor.
        trust_category = not (program.restrictions or {}).get("marketplace")

        def is_main(row, article: Article, corrections: dict[str, list[str]] | None) -> bool:
            if names_console(query):
                return is_console(row.title, row.price)
            return is_main_product(query, article, corrections, trust_category=trust_category)

        async def find(corrections: dict[str, list[str]] | None = None) -> list[StoreOffer]:
            # Por precio, los juegos o los recambios llenarían la lista antes de llegar al producto.
            main = await read(corrections, only_main=True) if names_console(query) or is_generic(query) else []
            if len(main) == MAX_OFFERS:
                return main
            shown = {offer.url for offer in main}
            rest = [offer for offer in await read(corrections) if offer.url not in shown]
            return [*main, *rest][:MAX_OFFERS]

        async def read(corrections: dict[str, list[str]] | None, only_main: bool = False) -> list[StoreOffer]:
            """Sigue leyendo hasta llenar la lista: lo más barato suelen ser las fundas."""
            nonlocal complete
            patterns = [pattern for _, pattern in search_terms(normalize(query), corrections)]
            min_price = Decimal(0)
            if only_main and names_console(query):
                min_price = CONSOLE_MIN_PRICE
            elif only_main:
                patterns.append(main_product_pattern(query, corrections, trust_category=trust_category))
            offers: list[StoreOffer] = []
            for number in range(_MAX_READS):
                rows = await repo.search_feed(
                    program, patterns, updated_after=updated_after, limit=_ROWS_PER_READ,
                    offset=number * _ROWS_PER_READ, min_price=min_price,
                )
                articles = [_article(row) for row in rows]
                accepted = set(map(id, matching_articles(query, articles, corrections)))
                offers += [
                    self._offer(row, only_main) for row, article in zip(rows, articles)
                    if id(article) in accepted and is_network_tracking_url(row.tracking_url)
                    and not _HOME_PAGE.fullmatch(row.merchant_url or "")
                    and (not only_main or is_main(row, article, corrections))
                ]
                if len(rows) < _ROWS_PER_READ or len(offers) >= MAX_OFFERS:
                    break
            else:
                complete = False
            return offers[:MAX_OFFERS]

        offers = await find()
        words = correctable_words(query)
        if offers or not words:
            return offers, complete
        corrections = suggest_corrections(query, await repo.feed_words(program, words))
        return (await find(corrections) if corrections else []), complete

    def _offer(self, row, main: bool) -> StoreOffer:
        return StoreOffer(
            title=row.title,
            url=row.tracking_url,
            price=row.price,
            shipping=parse_money(row.delivery_cost),
            in_stock=None if self.unconfirmed and row.in_stock else row.in_stock,
            refurbished=(row.condition or "").lower() not in ("", "new") or is_refurbished(row.title),
            main=main,
            unconfirmed=self.unconfirmed,
            updated_at=row.provider_updated_at,
        )


def _in_catalog_words(query: str) -> str:
    if is_accessory(query):
        return query  # «funda móvil» no busca móviles
    return " ".join(_CATEGORY_WORDS.get(word, word) for word in query.split())


def _article(row) -> Article:
    category = row.category or ""
    if _ACCESSORY_URL.search(row.merchant_url or ""):
        category += " > Accesorios"
    return Article(row.title, row.brand or "", category)
