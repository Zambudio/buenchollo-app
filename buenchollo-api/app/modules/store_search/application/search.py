"""Pregunta a todas las tiendas a la vez: el fallo de una nunca oculta a otra."""

import asyncio
import logging
from dataclasses import dataclass

from app.modules.store_search.domain import ports
from app.modules.store_search.domain.matching import is_console, wants_console
from app.modules.store_search.domain.ports import StoreOffer, StoreResult, StoreSource

logger = logging.getLogger(__name__)

STORE_TIMEOUT_SECONDS = 13.0
MAX_OFFERS = 20


@dataclass(frozen=True)
class StoreSearchResult:
    query: str
    # Va siempre en su propio bloque: las normas de Amazon no dejan mezclarlo.
    amazon: StoreResult
    stores: list[StoreResult]
    offers: list[tuple[StoreResult, StoreOffer]]


async def _ask(source: StoreSource, query: str, timeout: float) -> StoreResult:
    try:
        return await asyncio.wait_for(source.search(query), timeout)
    except Exception as exc:
        # Sin traza: un error de SQL incluiría el texto buscado.
        logger.warning("Fallo buscando en %s (%s)", source.name, type(exc).__name__)
        return StoreResult(source.key, source.name, ports.UNAVAILABLE)


async def search_stores(
    query: str, amazon: StoreSource, others: list[StoreSource], *, timeout: float = STORE_TIMEOUT_SECONDS
) -> StoreSearchResult:
    first, *rest = await asyncio.gather(*(_ask(source, query, timeout) for source in (amazon, *others)))
    offers = [(store, offer) for store in rest for offer in store.offers if offer.price is not None]
    console_first = wants_console(query)
    # Con el envío que la tienda cobra aparte: si no, parecería más barata de lo que es.
    offers.sort(key=lambda entry: (
        not (console_first and is_console(entry[1].title, entry[1].price)), not entry[1].main,
        entry[1].in_stock is False,
        entry[1].price + (entry[1].shipping or 0),
    ))
    return StoreSearchResult(query, first, rest, offers[:MAX_OFFERS])
