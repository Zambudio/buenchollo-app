"""Amazon en el buscador de otras tiendas: caché, una sola petición por texto,
tope diario propio y siempre detrás de las publicaciones."""

import asyncio
import logging
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from datetime import datetime, timezone

from app.modules.deal_autopilot.domain.identity import title_key
from app.modules.products.application.preview_product_from_url import (
    ProductProviderBusyError,
    ProductProviderUnavailableError,
)
from app.modules.store_search.domain import ports
from app.modules.store_search.domain.matching import matching_articles, relaxations, words_of
from app.modules.store_search.domain.ports import StoreOffer, StoreResult
from app.modules.store_search.infrastructure.repository import BUSY, OVER_LIMIT, PAUSED, StoreSearchRepository

logger = logging.getLogger(__name__)

MAX_OFFERS = 6
TURN_ATTEMPTS = 10
SECONDS_BETWEEN_ATTEMPTS = 0.4


def select_offers(query: str, found: list) -> list[StoreOffer]:
    """Los que son lo que se busca, en el orden de Amazon. De los que solo
    cambian de color se queda el nuevo más barato."""
    articles = [article for article, _ in found]
    accepted = set(map(id, matching_articles(query, articles, *relaxations(query, words_of(articles)))))
    best: dict[str, StoreOffer] = {}
    for article, offer in found:
        if id(article) not in accepted:
            continue
        key = title_key(article.brand, article.title) or article.title
        current = best.get(key)
        if current is None or (offer.price is not None and (current.price is None or offer.price < current.price)):
            best[key] = offer
    return list(best.values())[:MAX_OFFERS]


class AmazonSource:
    key, name = "amazon", "Amazon"

    def __init__(
        self,
        client,
        open_session: Callable[[], AbstractAsyncContextManager],
        daily_limit: int,
        *,
        sleep=asyncio.sleep,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        self._client = client
        self._open_session = open_session
        self._daily_limit = daily_limit
        self._sleep = sleep
        self._clock = clock
        self._running: dict[str, asyncio.Task[StoreResult]] = {}

    async def search(self, query: str) -> StoreResult:
        """Dos personas buscando lo mismo a la vez gastan una sola llamada. `shield`:
        si una cierra la pestaña, la otra sigue esperando su respuesta."""
        task = self._running.get(query)
        if task is None:
            task = asyncio.create_task(self._search(query))
            self._running[query] = task
            task.add_done_callback(lambda _: self._running.pop(query, None))
        return await asyncio.shield(task)

    async def _search(self, query: str) -> StoreResult:
        if cached := await self._cached(query):
            return cached
        if self._daily_limit <= 0:
            return self._result(ports.LIMIT)
        try:
            # Antes de pedir turno: renovar el token después retrasaría la llamada.
            await asyncio.to_thread(self._client._get_token)
            refused = await self._wait_turn(query)
            if refused is not None:
                return refused
            found = await asyncio.to_thread(self._client.search, query)
        except ProductProviderUnavailableError as exc:
            logger.warning("Amazon no responde al buscador de otras tiendas: %s", exc)
            if isinstance(exc, ProductProviderBusyError) and exc.rate_limited:
                async with self._open_session() as session:
                    await StoreSearchRepository(session).back_off_amazon(self._clock())
                    await session.commit()
            return self._result(ports.UNAVAILABLE)
        now, offers = self._clock(), select_offers(query, found)
        async with self._open_session() as session:
            repo = StoreSearchRepository(session)
            await repo.save(query, offers, now)
            await repo.amazon_answered()
            await session.commit()
        return self._found(offers, now)

    async def _cached(self, query: str) -> StoreResult | None:
        async with self._open_session() as session:
            cached = await StoreSearchRepository(session).cached(query, self._clock())
        return self._found(*cached) if cached else None

    async def _wait_turn(self, query: str) -> StoreResult | None:
        """None: adelante. Si no, lo que hay que responder sin llamar."""
        for _ in range(TURN_ATTEMPTS):
            async with self._open_session() as session:
                turn = await StoreSearchRepository(session).take_amazon_turn(self._daily_limit, self._clock())
                await session.commit()
            if turn == OVER_LIMIT:
                return self._result(ports.LIMIT)
            if turn == PAUSED:
                return self._result(ports.UNAVAILABLE)
            if turn != BUSY:
                return None
            await self._sleep(SECONDS_BETWEEN_ATTEMPTS)
            # Quizá el turno era de otro proceso buscando lo mismo.
            if cached := await self._cached(query):
                return cached
        return self._result(ports.UNAVAILABLE)

    def _found(self, offers: list[StoreOffer], at: datetime) -> StoreResult:
        return StoreResult(self.key, self.name, ports.OK if offers else ports.EMPTY, at, offers)

    def _result(self, status: str) -> StoreResult:
        return StoreResult(self.key, self.name, status)
