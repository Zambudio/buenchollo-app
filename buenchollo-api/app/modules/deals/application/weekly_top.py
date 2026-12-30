"""Caso de uso: el ranking de la semana.

Los chollos activos con más descuento publicados por primera vez en la
semana (`deals.domain.week`): un chollo antiguo que se reactiva no cuenta. Lo usan el lateral «Top de la semana» de la portada y el
resumen «Los chollos de la semana» de los domingos, que además comprueba el
precio en Amazon antes de salir. Se calcula en cada petición: cada chollo nuevo con
buen descuento entra al momento y los que dejan de estar en oferta salen solos.

Los chollos de Awin/Tradedoubler solo entran si siguen cumpliendo sus reglas
de publicación (programa aprobado, datos no caducados…), como en
`/telegram/notify`.
"""

import logging
from collections.abc import AsyncIterator
from datetime import datetime, timezone

from app.modules.affiliates.application.programs import needs_network_rules
from app.modules.deals.domain.week import week_window

logger = logging.getLogger(__name__)

WEEKLY_TOP_MAX = 10
# Se piden más de los que se muestran por si alguno no pasa las reglas de afiliación;
# si no bastan, los siguientes.
_CANDIDATES = 25


async def _publishable(deal, guard) -> bool:
    if guard is None:
        return True
    from app.modules.deals.application.deal_service import _GUARD_FIELDS

    data = {column: getattr(deal, column, None) for column in _GUARD_FIELDS}
    data["status"] = "active"
    if not needs_network_rules(data):
        return True
    blockers = await guard.blockers_for(data)
    if blockers:
        logger.info("Ranking semanal: se omite %s (%s)", getattr(deal, "slug", "?"), ", ".join(blockers))
    return not blockers


async def weekly_ranking(repo, guard=None, now: datetime | None = None) -> AsyncIterator:
    """Todos los de la semana que se pueden publicar, de más a menos descuento."""
    since = week_window(now or datetime.now(timezone.utc)).since
    offset = 0
    while True:
        page = await repo.get_top_discount_active_since(since, limit=_CANDIDATES, offset=offset)
        for deal in page:
            if await _publishable(deal, guard):
                yield deal
        if len(page) < _CANDIDATES:
            return
        offset += len(page)


async def weekly_top(repo, guard=None, limit: int = WEEKLY_TOP_MAX, now: datetime | None = None) -> list:
    limit = min(limit, WEEKLY_TOP_MAX)
    deals = []
    async for deal in weekly_ranking(repo, guard, now):
        deals.append(deal)
        if len(deals) == limit:
            break
    return deals
