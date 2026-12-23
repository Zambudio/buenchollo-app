from dataclasses import asdict
from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import case, delete, exists, func, or_, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.deal_autopilot.domain.models import AutopilotState
from app.modules.products.domain.models import AmazonApiState
from app.modules.products.infrastructure.amazon_pace import SECONDS_PER_CALL
from app.modules.store_search.domain.models import StoreSearchCache, StoreSearchClick
from app.modules.store_search.domain.ports import StoreOffer

CACHE_TTL = timedelta(hours=1)
CLICK_RETENTION_MONTHS = 25
TAKEN, BUSY, OVER_LIMIT, PAUSED = "taken", "busy", "over_limit", "paused"
_FIRST_BACKOFF_MINUTES, _MAX_BACKOFF_MINUTES = 10, 120
_MADRID = ZoneInfo("Europe/Madrid")


def _to_json(offer: StoreOffer) -> dict:
    return {k: str(v) if isinstance(v, Decimal) else v for k, v in asdict(offer).items() if v is not None}


def _from_json(data: dict) -> StoreOffer:
    return StoreOffer(**{k: Decimal(v) if k in ("price", "used_price") else v for k, v in data.items()})


class StoreSearchRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    # ── Caché ───────────────────────────────────────────────────────────────

    async def cached(self, query: str, now: datetime) -> tuple[list[StoreOffer], datetime] | None:
        row = (await self.session.execute(
            select(StoreSearchCache.offers, StoreSearchCache.fetched_at)
            .where(StoreSearchCache.query == query, StoreSearchCache.fetched_at > now - CACHE_TTL)
        )).first()
        return ([_from_json(o) for o in row.offers], row.fetched_at) if row else None

    async def save(self, query: str, offers: list[StoreOffer], now: datetime) -> None:
        """Guarda y, de paso, borra lo caducado."""
        await self.session.execute(delete(StoreSearchCache).where(StoreSearchCache.fetched_at <= now - CACHE_TTL))
        values = {"offers": [_to_json(o) for o in offers], "fetched_at": now}
        await self.session.execute(
            pg_insert(StoreSearchCache).values(query=query, **values)
            .on_conflict_do_update(index_elements=["query"], set_=values)
        )

    # ── Cuota de Amazon ─────────────────────────────────────────────────────

    async def take_amazon_turn(self, daily_limit: int, now: datetime) -> str:
        """Gasta una llamada del tope del buscador solo si nadie más está llamando y
        Amazon no nos ha frenado (tampoco a la publicación automática). En una sola
        orden: dos procesos no pueden pasar a la vez."""
        s, today = AmazonApiState, now.astimezone(_MADRID).date()
        same_day = s.search_calls_day == today
        used = case((same_day, s.search_calls), else_=0)
        clock = func.clock_timestamp()
        await self.session.execute(pg_insert(s).values(id=1).on_conflict_do_nothing())
        taken = await self.session.execute(
            update(s)
            .where(
                s.id == 1,
                used < daily_limit,
                or_(s.next_call_at.is_(None), s.next_call_at <= clock),
                or_(s.search_backoff_until.is_(None), s.search_backoff_until <= now),
                ~exists().where(AutopilotState.amazon_backoff_until > now),
            )
            .values(
                search_calls=used + 1,
                search_calls_day=today,
                next_call_at=clock + func.make_interval(0, 0, 0, 0, 0, 0, SECONDS_PER_CALL),
            )
            .returning(s.id)
            .execution_options(synchronize_session=False)
        )
        if taken.first():
            return TAKEN
        row = (await self.session.execute(
            select(
                used.label("used"),
                or_(
                    func.coalesce(s.search_backoff_until > now, False),
                    exists().where(AutopilotState.amazon_backoff_until > now),
                ).label("paused"),
            ).where(s.id == 1)
        )).one()
        if row.paused:
            return PAUSED
        return OVER_LIMIT if row.used >= daily_limit else BUSY

    async def back_off_amazon(self, now: datetime) -> None:
        """Cada 429 seguido dobla la espera del buscador: 10, 20, 40… hasta 120 minutos."""
        s = AmazonApiState
        minutes = case(
            (s.search_backoff_minutes > 0, func.least(s.search_backoff_minutes * 2, _MAX_BACKOFF_MINUTES)),
            else_=_FIRST_BACKOFF_MINUTES,
        )
        await self.session.execute(
            update(s).where(s.id == 1).values(
                search_backoff_minutes=minutes,
                search_backoff_until=now + func.make_interval(0, 0, 0, 0, 0, minutes),
            ).execution_options(synchronize_session=False)
        )

    async def amazon_answered(self) -> None:
        await self.session.execute(
            update(AmazonApiState).where(AmazonApiState.id == 1, AmazonApiState.search_backoff_minutes > 0)
            .values(search_backoff_minutes=0, search_backoff_until=None)
            .execution_options(synchronize_session=False)
        )

    # ── Clics y limpieza ────────────────────────────────────────────────────

    async def add_click(self, store: str, day: date) -> None:
        await self.session.execute(
            pg_insert(StoreSearchClick).values(click_date=day, store=store, clicks=1)
            .on_conflict_do_update(
                index_elements=["click_date", "store"], set_={"clicks": StoreSearchClick.clicks + 1}
            )
        )

    async def delete_expired(self) -> None:
        """La caché se vacía entera una vez al día: nada llega a las 24 h."""
        await self.session.execute(delete(StoreSearchCache))
        await self.session.execute(
            delete(StoreSearchClick).where(
                StoreSearchClick.click_date
                < func.current_date() - text(f"interval '{CLICK_RETENTION_MONTHS} months'")
            )
        )
