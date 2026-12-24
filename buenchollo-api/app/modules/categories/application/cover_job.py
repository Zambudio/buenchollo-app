"""Job del scheduler: refresca las portadas de categorías cada hora."""

import asyncio
import logging

from app.core.config import Settings
from app.core.jobs import job_session

logger = logging.getLogger(__name__)


async def _run(settings: Settings) -> None:
    # Import diferido: el factory arrastra los clientes de Amazon y Supabase.
    from app.modules.categories.infrastructure.factory import build_cover_service

    async with job_session(settings) as session:
        try:
            result = await build_cover_service(session, settings).refresh(session.commit)
            await session.commit()
            logger.info(
                "Portadas de categorías: %s desde chollos, %s desde Amazon, %s sin foto",
                result.from_deals,
                result.from_amazon,
                len(result.still_missing),
            )
        except Exception:
            await session.rollback()
            logger.exception("Fallo refrescando las portadas de categorías")


def run_category_cover_refresh(settings: Settings) -> None:
    asyncio.run(_run(settings))
