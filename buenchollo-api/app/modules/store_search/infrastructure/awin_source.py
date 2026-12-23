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
    is_refurbished,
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
# El catálogo no dice «móvil» en el título: la pista está en su categoría.
_CATEGORY_WORDS = {
    "movil": "smartphone", "moviles": "smartphone", "telefono": "smartphone", "cascos": "auriculares",
    "reloj": "smartwatch", "tele": "televisor", "television": "televisor", "tv": "televisor",
}
# Samsung no traduce las correas («Sport Band») ni las clasifica: solo lo dice su dirección.
_ACCESSORY_URL = re.compile(r"/(?:[a-z]+-)*accessories/")
# Seguros y lotes retirados que llevan a la portada: ahí no se compra ese artículo.
_HOME_PAGE = re.compile(r"https://[^/]+/?(?:[a-z]{2}/?)?")


class AwinCatalogSource:
    def __init__(
        self,
        advertiser_id: str,
        open_session: Callable[[], AbstractAsyncContextManager],
        slots: asyncio.Semaphore,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        self.key = f"awin-{advertiser_id}"
        self.name = "Otra tienda"
        self._advertiser_id = advertiser_id
        self._open_session = open_session
        self._clock = clock
        self._slots = slots

    async def search(self, query: str) -> StoreResult:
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
            offers = await self._offers(repo, program, _in_catalog_words(query), updated_after)
        return StoreResult(self.key, self.name, ports.OK if offers else ports.EMPTY, updated_at, offers)

    async def _offers(
        self, repo: AffiliateRepository, program: AffiliateProgram, query: str, updated_after: datetime
    ) -> list[StoreOffer]:
        async def find(corrections: dict[str, list[str]] | None = None) -> list[StoreOffer]:
            consoles = []
            if names_console(query):
                # Por precio, los juegos llenarían la lista antes de llegar a la consola.
                consoles = await read(corrections, only_consoles=True)
            shown = {offer.url for offer in consoles}
            rest = [offer for offer in await read(corrections) if offer.url not in shown]
            return [*consoles, *rest][:MAX_OFFERS]

        async def read(corrections: dict[str, list[str]] | None, only_consoles: bool = False) -> list[StoreOffer]:
            """Sigue leyendo hasta llenar la lista: lo más barato suelen ser las fundas."""
            patterns = [pattern for _, pattern in search_terms(normalize(query), corrections)]
            offers: list[StoreOffer] = []
            for number in range(_MAX_READS):
                rows = await repo.search_feed(
                    program, patterns, updated_after=updated_after, limit=_ROWS_PER_READ,
                    offset=number * _ROWS_PER_READ, min_price=CONSOLE_MIN_PRICE if only_consoles else Decimal(0),
                )
                articles = [_article(row) for row in rows]
                accepted = set(map(id, matching_articles(query, articles, corrections)))
                offers += [
                    _offer(row) for row, article in zip(rows, articles)
                    if id(article) in accepted and is_network_tracking_url(row.tracking_url)
                    and not _HOME_PAGE.fullmatch(row.merchant_url or "")
                    and (not only_consoles or is_console(row.title, row.price))
                ]
                if len(rows) < _ROWS_PER_READ or len(offers) >= MAX_OFFERS:
                    break
            return offers[:MAX_OFFERS]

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


def _article(row) -> Article:
    category = row.category or ""
    if _ACCESSORY_URL.search(row.merchant_url or ""):
        category += " > Accesorios"
    return Article(row.title, row.brand or "", category)


def _offer(row) -> StoreOffer:
    return StoreOffer(
        title=row.title,
        url=row.tracking_url,
        price=row.price,
        shipping=parse_money(row.delivery_cost),
        in_stock=row.in_stock,
        refurbished=(row.condition or "").lower() not in ("", "new") or is_refurbished(row.title),
        updated_at=row.provider_updated_at,
    )
