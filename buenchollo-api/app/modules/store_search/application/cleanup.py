import asyncio
import logging

from app.core.config import Settings
from app.core.jobs import job_session
from app.modules.store_search.infrastructure.repository import StoreSearchRepository

logger = logging.getLogger(__name__)


async def _run(settings: Settings) -> bool:
    if not settings.database_url:
        return False
    try:
        async with job_session(settings) as session:
            await StoreSearchRepository(session).delete_expired()
            await session.commit()
        return True
    except Exception:
        logger.exception("Fallo limpiando el buscador en otras tiendas")
        return False


def run_store_search_cleanup(settings: Settings) -> bool:
    return asyncio.run(_run(settings))
