from datetime import date, datetime, timedelta, timezone

from sqlalchemy import Date, Integer, String, bindparam, delete, exists, func, literal, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.analytics.domain.models import SearchMiss

MAX_TEXTS_PER_DAY = 500
RETENTION_DAYS = 90


class SearchMissRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add(self, query: str, day: date) -> None:
        """Suma una búsqueda. Pasado el tope diario solo cuentan los textos ya guardados."""
        text_param = bindparam("query", query, String)
        day_param = bindparam("day", day, Date)
        same_day = SearchMiss.search_date == day_param
        allowed = or_(
            exists().where(same_day, SearchMiss.query == text_param),
            select(func.count()).select_from(SearchMiss).where(same_day).scalar_subquery() < MAX_TEXTS_PER_DAY,
        )
        await self.session.execute(
            pg_insert(SearchMiss)
            .from_select(
                ["search_date", "query", "times"],
                select(day_param, text_param, literal(1, Integer)).where(allowed),
            )
            .on_conflict_do_update(
                index_elements=["search_date", "query"],
                set_={"times": SearchMiss.times + 1},
            )
        )

    async def delete_expired(self) -> None:
        limit = datetime.now(timezone.utc).date() - timedelta(days=RETENTION_DAYS)
        await self.session.execute(delete(SearchMiss).where(SearchMiss.search_date < limit))
