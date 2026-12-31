"""Acceso a datos del publicador automático. Consultas estrechas (ADR-028): solo
las columnas que hacen falta y nunca textos largos ni imágenes."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import String, and_, case, cast, delete, func, or_, select, text, tuple_, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased, defer

from app.modules.catalog.domain.offer_rules import RulesConfig, rules_config_from
from app.modules.catalog.domain.models import PriceHistory, ProductListing
from app.modules.catalog.domain.price_history import SOURCE_PRICE_CHECK
from app.modules.categories.domain.models import Category
from app.modules.deal_autopilot.domain.identity import ProductIndex, ProductRef, title_keys
from app.modules.deal_autopilot.domain.models import (
    DISCARDED,
    FROM_SEARCH,
    MODE_LIVE,
    MODE_OFF,
    PUBLISHED,
    READY,
    RESERVED,
    AutopilotCandidate,
    AutopilotProduct,
    AutopilotState,
)
from app.modules.deal_autopilot.domain.returns import (
    FINAL_DISCARDS,
    RETURN_MIN_DISCOUNT,
    RETURN_TRIES_FOR,
    Ficha,
)
from app.modules.deal_autopilot.domain.rhythm import MADRID
from app.modules.deal_autopilot.domain.rules import OWNER_REMOVED, Offer, PriceStats, SeenPrices
from app.modules.deal_autopilot.domain.similar import Kind, product_types
from app.modules.deals.domain.models import Deal
from app.modules.scheduled_deals.domain.models import ORIGIN_AUTO, ORIGIN_MANUAL, ScheduledDeal, ScheduledDealStatus
from app.modules.scheduled_tasks.domain.models import ScheduledTask
from app.modules.stores.domain.models import Store
from app.modules.telegram.domain.models import TelegramPublication

# Un candidato que lleva este tiempo sin aparecer en las búsquedas ya no vale.
FRESH_FOR = timedelta(hours=24)
# Borradores a mano que se respetan: el dueño los tiene a medias.
DRAFTS_SINCE = timedelta(days=90)
FIRST_BACKOFF_MINUTES, MAX_BACKOFF_MINUTES = 10, 120
TESTED_LIMIT = 500
# La revisión diaria acaba de mirar el precio de esa ficha.
JUST_CHECKED = timedelta(hours=1)
# Al publicar, la web y Telegram se fechan casi a la vez: es la misma publicación.
SAME_PUBLICATION = timedelta(hours=1)


@dataclass(frozen=True)
class CategoryNode:
    id: str
    name: str
    slug: str
    parent_id: str | None


@dataclass(frozen=True)
class QueuedCandidate:
    """Lo justo de un candidato para elegir: sin textos."""

    id: str
    asin: str
    parent_asin: str | None
    title_keys: tuple[str, ...]
    brand: str | None
    target: str
    family: str
    score: float
    seller_id: str | None
    tested_at: datetime | None
    kind: Kind
    # Solo en los que vuelven: su ficha y hasta qué precio pueden salir.
    deal_id: str | None = None
    max_price: float | None = None

    @property
    def ref(self) -> ProductRef:
        return ProductRef(self.asin, self.parent_asin, self.title_keys)


@dataclass(frozen=True)
class QueueGroup:
    """Los candidatos en cola con la misma marca, búsqueda y subcategoría."""

    brand: str | None
    target: str
    slug: str | None

    @property
    def kind(self) -> Kind:
        return Kind(self.brand, product_types(self.slug, self.target))


@dataclass(frozen=True)
class Publication:
    """Algo publicado o por publicar, con lo justo para no repetir."""

    at: datetime
    family: str | None
    kind: Kind


@dataclass(frozen=True)
class SentDeal:
    """La última publicación de una ficha, en Telegram o en la web."""

    deal_id: str
    ref: ProductRef
    at: datetime
    price: Decimal


@dataclass(frozen=True)
class DealPast:
    """Qué pasó antes con un chollo que vuelve."""

    ref: ProductRef
    pending: bool  # tiene una programación esperando su hora
    cancelled_at: datetime | None  # la última no salió por precio o stock
    came_back_at: datetime | None  # cuándo volvió a estar en oferta o a su precio programado
    published_at: datetime | None  # última vez que se publicó, en Telegram o en la web
    noticed_at: datetime | None  # aviso a Admin de antes de la ADR-033


def _deal_ref(row) -> ProductRef:
    return ProductRef(
        (row.external_id or "").upper(), row.parent_asin or None, tuple(title_keys(row.brand or "", row.title))
    )


class AutopilotRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def commit(self) -> None:
        await self.session.commit()

    async def rollback(self) -> None:
        await self.session.rollback()

    def savepoint(self):
        return self.session.begin_nested()

    # ── Estado ──────────────────────────────────────────────────────────────

    async def state(self, *, with_brands: bool = False) -> AutopilotState | None:
        """Sin las marcas salvo que se pidan: esto se lee cada 5 minutos."""
        query = select(AutopilotState).where(AutopilotState.id == 1)
        if not with_brands:
            query = query.options(defer(AutopilotState.brands, raiseload=True))
        return (
            await self.session.execute(query.execution_options(populate_existing=True))
        ).scalar_one_or_none()

    async def mode(self) -> str:
        """El modo guardado ahora mismo. Sin fila, apagado."""
        value = (await self.session.execute(select(AutopilotState.mode).where(AutopilotState.id == 1))).scalar()
        return value or MODE_OFF

    async def update_state(self, **values) -> None:
        await self.session.execute(
            update(AutopilotState).where(AutopilotState.id == 1).values(**values)
            .execution_options(synchronize_session=False)
        )

    async def ensure_state(self) -> None:
        await self.session.execute(
            pg_insert(AutopilotState).values(id=1, mode=MODE_OFF).on_conflict_do_nothing(index_elements=["id"])
        )

    async def look_again(self) -> None:
        """La cola ha cambiado: el próximo turno la vuelve a cargar."""
        await self.update_state(queue_checked_at=None)

    async def mark_failing(self, detail: str, now: datetime, *, sending: bool, same_failure: timedelta) -> None:
        """Un fallo muy posterior al último es otra avería, no la misma."""
        S = AutopilotState
        goes_on = and_(S.failing_since.is_not(None), S.last_failure_at > now - same_failure)
        await self.update_state(
            last_failure=detail,
            last_failure_at=now,
            failing_since=case((goes_on, S.failing_since), else_=now),
            failing_to_send=or_(and_(goes_on, S.failing_to_send), sending),
        )

    async def clear_failure(self, *, sent: bool = False) -> None:
        """Vuelve a funcionar. Un fallo de envío solo lo cierra un envío (`sent`)."""
        S = AutopilotState
        conditions = [S.id == 1, S.failing_since.is_not(None)]
        if not sent:
            conditions.append(S.failing_to_send.is_(False))
        await self.session.execute(
            update(S).where(*conditions).values(failing_since=None, failing_to_send=False)
            .execution_options(synchronize_session=False)
        )

    async def take_amazon_call(self, limit: int, now: datetime) -> bool:
        today = now.astimezone(MADRID).date()
        same_day = AutopilotState.amazon_calls_day == today
        taken = await self.session.execute(
            update(AutopilotState)
            .where(
                AutopilotState.id == 1,
                or_(AutopilotState.amazon_backoff_until.is_(None), AutopilotState.amazon_backoff_until <= now),
                or_(
                    AutopilotState.amazon_calls_day.is_distinct_from(today) if limit > 0 else text("false"),
                    and_(same_day, AutopilotState.amazon_calls < limit),
                ),
            )
            .values(amazon_calls=case((same_day, AutopilotState.amazon_calls + 1), else_=1), amazon_calls_day=today)
            .returning(AutopilotState.id)
            .execution_options(synchronize_session=False)
        )
        return taken.first() is not None

    async def back_off_amazon(self, now: datetime) -> None:
        """Cada 429 seguido dobla la espera: 10, 20, 40… hasta 120 minutos."""
        current = (await self.session.execute(select(AutopilotState.amazon_backoff_minutes))).scalar() or 0
        minutes = min(MAX_BACKOFF_MINUTES, current * 2) if current else FIRST_BACKOFF_MINUTES
        await self.update_state(amazon_backoff_minutes=minutes, amazon_backoff_until=now + timedelta(minutes=minutes))

    async def amazon_answered(self) -> None:
        await self.session.execute(
            update(AutopilotState)
            .where(AutopilotState.id == 1, AutopilotState.amazon_backoff_minutes > 0)
            .values(amazon_backoff_minutes=0, amazon_backoff_until=None)
            .execution_options(synchronize_session=False)
        )

    # ── Productos vistos ────────────────────────────────────────────────────

    async def price_stats(self, prices: dict[str, float | None], today: date) -> dict[str, PriceStats]:
        """Resumen de los precios vistos antes de hoy. Si hoy ya se apuntó, se resta
        el precio actual: con el mismo precio, todas las búsquedas del día deciden igual."""
        rows = await self.session.execute(
            select(AutopilotProduct).where(AutopilotProduct.asin.in_(list(prices)), AutopilotProduct.seen_days > 0)
            .execution_options(populate_existing=True)
        )
        found = {}
        for p in rows.scalars():
            days, total = p.seen_days, float(p.sum_price)
            if p.last_seen_on == today:
                days, total = days - 1, total - (prices[p.asin] or 0)
            if days > 0:
                found[p.asin] = PriceStats(
                    days=days,
                    average=total / days,
                    minimum=float(p.min_price),
                    maximum=float(p.max_price),
                    span_days=(today - p.first_seen_on).days,
                )
        return found

    async def seen_prices(self, asins: Iterable[str], today: date) -> dict[str, SeenPrices]:
        """Lo visto por este buscador y, antes de hoy, por la revisión diaria del
        catálogo, que lleva más tiempo. Lo propio incluye lo de hoy: si no, un
        inflado descartado por la mañana volvería a entrar en la búsqueda siguiente."""
        asins = list(asins)
        P, H = AutopilotProduct, PriceHistory
        own = await self.session.execute(
            select(P.asin, P.seen_days, P.max_price, P.first_seen_on)
            .where(P.asin.in_(asins), P.seen_days > 0)
        )
        found = {
            asin: SeenPrices(days, float(maximum), (today - first).days) for asin, days, maximum, first in own
        }
        catalog = await self.session.execute(
            select(ProductListing.external_id, func.count(H.observed_on.distinct()), func.max(H.price),
                   func.min(H.observed_on))
            .join(H, H.listing_id == ProductListing.id)
            .where(ProductListing.external_id.in_(asins), H.observed_on < today)
            .group_by(ProductListing.external_id)
        )
        for asin, days, maximum, first in catalog:
            found[asin] = SeenPrices(days, float(maximum), (today - first).days).merge(found.get(asin))
        return found

    async def record_seen(self, offer: Offer, reasons: list[str], today: date) -> None:
        """Apunta el precio (uno por día) y los filtros que no ha pasado."""
        price = offer.price or 0
        priced = price > 0
        P = AutopilotProduct
        values = dict(asin=offer.asin, parent_asin=offer.parent_asin or "", reasons=reasons, last_seen_on=today)
        if priced:
            values |= dict(seen_days=1, min_price=price, max_price=price, sum_price=price, first_seen_on=today)
        stmt = pg_insert(P).values(**values)
        changes = {
            "parent_asin": stmt.excluded.parent_asin,
            "reasons": stmt.excluded.reasons,
            "last_seen_on": today,
            "updated_at": func.now(),
        }
        if priced:
            new_day = or_(P.seen_days == 0, P.last_seen_on.is_distinct_from(today))
            changes |= {
                "seen_days": case((new_day, P.seen_days + 1), else_=P.seen_days),
                "sum_price": case((new_day, P.sum_price + price), else_=P.sum_price),
                "min_price": func.least(P.min_price, price),
                "max_price": func.greatest(P.max_price, price),
                "first_seen_on": func.coalesce(P.first_seen_on, today),
            }
        await self.session.execute(stmt.on_conflict_do_update(index_elements=["asin"], set_=changes))

    async def save_parents(self, parents: dict[str, str], asked: Iterable[str]) -> None:
        """Los consultados sin respuesta quedan como «sin padre»: no se repite."""
        for asin in asked:
            stmt = pg_insert(AutopilotProduct).values(asin=asin, parent_asin=parents.get(asin, ""))
            await self.session.execute(
                stmt.on_conflict_do_update(index_elements=["asin"], set_={"parent_asin": stmt.excluded.parent_asin})
            )

    async def filter_counts(self, since: date) -> dict:
        """Productos distintos vistos desde `since`: cuántos no pasó cada filtro
        y para cuántos fue el único motivo (lo que de verdad limita la cantidad)."""
        rows = (await self.session.execute(text(
            "SELECT r.reason, count(*) AS total, count(*) FILTER (WHERE jsonb_array_length(p.reasons) = 1) AS only_this "
            "FROM autopilot_products p CROSS JOIN LATERAL jsonb_array_elements_text(p.reasons) AS r(reason) "
            "WHERE p.last_seen_on >= :since GROUP BY r.reason ORDER BY total DESC"
        ), {"since": since})).all()
        seen, passed = (await self.session.execute(text(
            "SELECT count(*), count(*) FILTER (WHERE jsonb_array_length(reasons) = 0) "
            "FROM autopilot_products WHERE last_seen_on >= :since"
        ), {"since": since})).one()
        return {
            "seen": seen,
            "passed": passed,
            "filters": [{"reason": r.reason, "total": r.total, "only_this": r.only_this} for r in rows],
        }

    # ── Cola ────────────────────────────────────────────────────────────────

    async def upsert_candidate(self, values: dict, now: datetime) -> None:
        """Alta o actualización con lo recién leído. No resucita lo descartado o
        publicado mientras dure su plazo (`not_before`), ni toca lo reservado. Uno
        que vuelve (ADR-033) sigue siéndolo hasta que sale, lo quita el dueño o caduca."""
        C = AutopilotCandidate
        values = {**values, "origin": FROM_SEARCH, "last_published_at": None}
        stmt = pg_insert(C).values(**values, status=READY, last_seen_at=now, updated_at=now)
        revives = and_(C.status.in_([DISCARDED, PUBLISHED]), or_(C.not_before.is_(None), C.not_before <= now))
        same_product_text = C.raw_title == stmt.excluded.raw_title
        await self.session.execute(stmt.on_conflict_do_update(
            index_elements=["asin"],
            set_={
                **{name: getattr(stmt.excluded, name) for name in values if name != "asin"},
                "last_seen_at": now,
                "updated_at": now,
                "status": case((revives, READY), else_=C.status),
                "attempts": case((revives, 0), else_=C.attempts),
                "discard_reason": case((revives, None), else_=C.discard_reason),
                "copy": case((and_(same_product_text, C.origin == FROM_SEARCH), C.copy), else_=None),
            },
            where=or_(
                C.origin == FROM_SEARCH,
                and_(C.status != RESERVED, or_(~self._returning(), C.last_seen_at < now - FRESH_FOR)),
            ),
        ))

    async def upsert_return(self, values: dict, now: datetime) -> bool:
        """Alta de uno que vuelve, o su fila si ya estaba en la cola. False si está
        reservado para salir: no se toca."""
        C = AutopilotCandidate
        values = {
            **values, "status": READY, "attempts": 0, "discard_reason": None, "scheduled_deal_id": None,
            "seller_id": None, "basis_type": None, "proposed_at": now, "last_seen_at": now, "updated_at": now,
            "not_before": None,
        }
        entered = await self.session.execute(
            pg_insert(C).values(**values)
            .on_conflict_do_update(
                index_elements=["asin"], set_={k: v for k, v in values.items() if k != "asin"},
                where=C.status != RESERVED,
            )
            .returning(C.id)
        )
        return entered.first() is not None

    @staticmethod
    def _returning():
        """Los que vuelven y aún pueden salir: en cola o con un descarte pasajero."""
        C = AutopilotCandidate
        return and_(
            C.origin != FROM_SEARCH,
            or_(C.status == READY, and_(C.status == DISCARDED, C.discard_reason.not_in(FINAL_DISCARDS))),
        )

    @staticmethod
    def _still_for_channels():
        """Lo propuesto antes de que la ficha volviera solo a la web ya no sale."""
        return or_(Deal.web_only_since.is_(None), Deal.web_only_since <= AutopilotCandidate.proposed_at)

    async def dated_returns_since(self, since: datetime) -> int:
        """Cuántos de los que volvieron tras terminar por fecha han entrado en la cola."""
        C = AutopilotCandidate
        return (await self.session.execute(
            select(func.count()).select_from(C).join(Deal, Deal.id == C.deal_id)
            .where(Deal.web_only_since >= since, C.proposed_at >= Deal.web_only_since)
        )).scalar_one()

    @staticmethod
    def _on_offer(now: datetime):
        """Fichas que la revisión acaba de ver en oferta."""
        return and_(
            Deal.status == "active", Deal.last_price_check_at >= now - JUST_CHECKED,
            Deal.previous_price > Deal.current_price,
        )

    async def renew_returns(self, now: datetime, *, on_since: datetime | None) -> int:
        """Pone al día los que vuelven y podrían salir, y devuelve a la cola los descartados
        cuyo plazo ha vencido, hasta 14 días después de proponerse. Los demás dejan de estar
        en ella al día siguiente y vuelven si recuperan el precio en ese tiempo. Lo que
        caducó antes de `on_since`, con el automático parado, no reaparece."""
        C = AutopilotCandidate
        conditions = [C.last_seen_at >= on_since - FRESH_FOR] if on_since is not None else []
        discount = (1 - Deal.current_price / func.nullif(Deal.previous_price, 0)) * 100
        due = or_(C.not_before.is_(None), C.not_before <= now)
        revives = and_(C.status == DISCARDED, due)
        renewed = await self.session.execute(
            update(C)
            .where(
                self._returning(), C.proposed_at >= now - RETURN_TRIES_FOR, Deal.id == C.deal_id,
                self._still_for_channels(), self._on_offer(now), Deal.current_price <= C.max_price, discount >= RETURN_MIN_DISCOUNT, *conditions,
            )
            .values(
                last_seen_at=now, price=Deal.current_price, previous_price=Deal.previous_price,
                discount_pct=func.coalesce(Deal.discount_percentage, C.discount_pct),
                status=case((due, READY), else_=C.status),
                attempts=case((revives, 0), else_=C.attempts),
                discard_reason=case((due, None), else_=C.discard_reason),
                not_before=case((due, None), else_=C.not_before),
            )
            .returning(C.id).execution_options(synchronize_session=False)
        )
        return len(renewed.all())

    async def removed_until(self, asin: str, now: datetime) -> datetime | None:
        """Si el dueño lo quitó de la cola, hasta cuándo dura su plazo."""
        C = AutopilotCandidate
        return (await self.session.execute(
            select(C.not_before).where(C.asin == asin, C.discard_reason == OWNER_REMOVED, C.not_before > now)
        )).scalar()

    async def review_config(self) -> RulesConfig:
        """Lo que el dueño ha configurado para la revisión diaria de precios."""
        config = await self.session.execute(
            select(ScheduledTask.config).where(ScheduledTask.task_type == "price_check")
        )
        return rules_config_from(config.scalar() or {})

    @classmethod
    def _came_back(cls, *, since: datetime | None = None):
        """Cuándo volvió esa ficha: cuando la reactivó la revisión (desde `since`) o cuando
        se canceló su programación, si ya está a aquel precio."""
        S = ScheduledDeal
        cancelled_at = (
            select(S.scheduled_at).where(
                S.deal_id == Deal.id, S.offer_price >= Deal.current_price,
                S.status.in_([ScheduledDealStatus.CANCELLED_PRICE, ScheduledDealStatus.CANCELLED_STOCK]),
            ).correlate(Deal).scalar_subquery()
        )
        recent = [Deal.published_at >= since] if since is not None else []
        return func.greatest(cancelled_at, case((and_(*recent, cls._reactivated_by_review()), Deal.published_at)))

    async def pending_returns(self, now: datetime, *, since: datetime) -> list[str]:
        """Fichas del dueño en oferta que volvieron y ni se han propuesto ni han salido
        desde entonces."""
        came_back = self._came_back(since=since)
        rows = (await self.session.execute(
            select(Deal.id, Deal.external_id, Deal.title, Deal.brand, AutopilotProduct.parent_asin, came_back.label("at"))
            .outerjoin(AutopilotProduct, AutopilotProduct.asin == func.upper(Deal.external_id))
            .where(
                self._on_offer(now), Deal.source.is_distinct_from("auto"), came_back.is_not(None),
                or_(Deal.admin_notified_at.is_(None), Deal.admin_notified_at < came_back),
                or_(Deal.web_only_since.is_(None), Deal.web_only_since < came_back),
            )
        )).all()
        gone = await self._published_again([(r.id, _deal_ref(r), r.at) for r in rows])
        return [r.id for r in rows if r.id not in gone]

    async def close_published_returns(self, now: datetime) -> None:
        """Cierra los que han salido por otra vía, ellos o una variante, después de proponerse."""
        C, P = AutopilotCandidate, AutopilotProduct
        rows = await self.session.execute(
            select(C.id, C.asin, C.title_keys, C.proposed_at, func.coalesce(C.parent_asin, P.parent_asin).label("parent"))
            .outerjoin(P, P.asin == C.asin)
            .where(self._returning(), C.proposed_at >= now - RETURN_TRIES_FOR)
        )
        gone = await self._published_again([
            (r.id, ProductRef(r.asin, r.parent or None, tuple(r.title_keys)), r.proposed_at) for r in rows
        ])
        if gone:
            await self.session.execute(
                update(C).where(C.id.in_(gone)).values(status=PUBLISHED, discard_reason=None)
                .execution_options(synchronize_session=False)
            )

    async def _published_again(self, waiting: list[tuple[str, ProductRef, datetime]]) -> set[str]:
        """De estos (id, producto, desde cuándo), los que se han publicado después."""
        if not waiting:
            return set()
        published = [
            (ProductIndex([sent.ref]), sent.at) for sent in await self.sent_deals(min(since for *_, since in waiting))
        ]
        return {id_ for id_, ref, since in waiting if any(at > since and ref in index for index, at in published)}

    async def sent_deals(self, after: datetime | None = None) -> list[SentDeal]:
        """La última publicación de cada ficha, si es posterior a `after`."""
        T, S = TelegramPublication, ScheduledDeal
        sent = (
            select(T.deal_id, T.sent_at, T.price).distinct(T.deal_id).order_by(T.deal_id, T.sent_at.desc()).subquery()
        )
        web_at = case((and_(Deal.status.in_(["active", "expired"]), ~self._dated_by_review()), Deal.published_at))
        at = func.greatest(sent.c.sent_at, S.scheduled_at, web_at)
        query = (
            select(
                Deal.id, Deal.external_id, Deal.title, Deal.brand, AutopilotProduct.parent_asin, at.label("at"),
                # `offer_price` puede ser el precio al que se programó y no al que salió.
                func.coalesce(
                    case((sent.c.sent_at >= at - SAME_PUBLICATION, sent.c.price)),
                    case((S.scheduled_at >= at - SAME_PUBLICATION, S.offer_price)),
                    Deal.offer_price, Deal.current_price,
                ).label("price"),
            )
            .outerjoin(sent, sent.c.deal_id == Deal.id)
            .outerjoin(S, and_(S.deal_id == Deal.id, S.status == ScheduledDealStatus.PUBLISHED))
            .outerjoin(AutopilotProduct, AutopilotProduct.asin == func.upper(Deal.external_id))
            .where(at.is_not(None) if after is None else at > after)
        )
        return [SentDeal(r.id, _deal_ref(r), r.at, r.price) for r in await self.session.execute(query)]

    async def past_of(self, deal_id: str) -> DealPast:
        T, S, C = TelegramPublication, ScheduledDeal, AutopilotCandidate
        sent_at = (await self.session.execute(select(func.max(T.sent_at)).where(T.deal_id == deal_id))).scalar()
        schedule = (await self.session.execute(select(S.status, S.scheduled_at).where(S.deal_id == deal_id))).first()
        web = (await self.session.execute(
            select(
                case((self._dated_by_review(), None), else_=Deal.published_at).label("at"),
                # Los que ya puso en cola la revisión llevan la misma marca que el aviso antiguo.
                case((
                    select(C.id).where(C.deal_id == Deal.id, C.proposed_at >= Deal.admin_notified_at).exists(), None
                ), else_=Deal.admin_notified_at).label("noticed_at"),
                self._came_back().label("came_back_at"),
                Deal.external_id, Deal.title, Deal.brand, AutopilotProduct.parent_asin,
            )
            .outerjoin(AutopilotProduct, AutopilotProduct.asin == func.upper(Deal.external_id))
            .where(Deal.id == deal_id)
        )).one()
        status = schedule.status if schedule else None
        sent_on_time = schedule.scheduled_at if status == ScheduledDealStatus.PUBLISHED else None
        cancelled = status in (ScheduledDealStatus.CANCELLED_PRICE, ScheduledDealStatus.CANCELLED_STOCK)
        return DealPast(
            ref=_deal_ref(web),
            pending=status == ScheduledDealStatus.SCHEDULED,
            cancelled_at=schedule.scheduled_at if cancelled else None,
            came_back_at=web.came_back_at,
            published_at=max((at for at in (sent_at, sent_on_time, web.at) if at is not None), default=None),
            noticed_at=web.noticed_at,
        )

    async def ficha(self, deal_id: str) -> Ficha | None:
        """Lo que se conserva de esa ficha, si sigue en oferta en la web."""
        row = (await self.session.execute(
            select(
                Deal.title, Deal.short_description, Deal.description, Deal.image_url, Deal.images, Deal.brand,
                Deal.category_id, Deal.subcategory_id, Deal.shipping_info, Deal.show_keepa_chart, Deal.expires_at,
                Deal.coupon_code, Deal.offer_price, Deal.current_price, Deal.previous_price,
            ).where(Deal.id == deal_id, Deal.status == "active")
        )).first()
        if row is None:
            return None
        # Al reactivarla, `offer_price` pasa a ser el de ahora: los de antes, en lo enviado.
        T = TelegramPublication
        sent = await self.session.execute(select(T.price, T.previous_price).where(T.deal_id == deal_id).distinct())
        *fields, offer_price, current_price, previous_price = row
        prices = {offer_price, current_price, previous_price, *(price for pair in sent for price in pair)} - {None}
        values = dict(zip(row._fields, fields, strict=False))
        return Ficha(**{**values, "images": tuple(row.images or ()), "prices": tuple(prices)})

    async def discard_ready(self, asins: list[str], reason: str) -> None:
        """Lo que estaba en cola y ya no pasa los filtros, que no valen para los que vuelven."""
        if asins:
            await self.session.execute(
                update(AutopilotCandidate)
                .where(AutopilotCandidate.asin.in_(asins), AutopilotCandidate.status == READY,
                       AutopilotCandidate.origin == FROM_SEARCH)
                .values(status=DISCARDED, discard_reason=reason)
                .execution_options(synchronize_session=False)
            )

    @classmethod
    def _ready(cls, now: datetime):
        C, T = AutopilotCandidate, TelegramPublication
        return (
            C.status == READY,
            C.last_seen_at >= now - FRESH_FOR,
            or_(C.not_before.is_(None), C.not_before <= now),
            # El dueño puede haber terminado, borrado o publicado a mano la ficha del que vuelve.
            or_(C.origin == FROM_SEARCH, select(Deal.id).where(
                Deal.id == C.deal_id, Deal.status == "active", cls._still_for_channels(),
                or_(Deal.published_at <= C.proposed_at, cls._reactivated_by_review()),
                ~select(T.id).where(T.deal_id == Deal.id, T.sent_at > C.proposed_at).correlate(Deal, C).exists(),
            ).correlate(C).exists()),
        )

    async def queue_size(self, now: datetime) -> int:
        return (await self.session.execute(
            select(func.count()).select_from(AutopilotCandidate).where(*self._ready(now))
        )).scalar_one()

    async def queue_preview(self, now: datetime, limit: int) -> list:
        C = AutopilotCandidate
        return list((await self.session.execute(
            select(C.asin, C.title, C.brand, C.family, C.price, C.previous_price, C.discount_pct, C.score,
                   C.origin, C.last_published_at)
            .where(*self._ready(now)).order_by(C.score.desc()).limit(limit)
        )).all())

    @staticmethod
    def _chosen_category():
        """La subcategoría que eligió la IA, si ya hay textos: es con la que saldría."""
        return cast(Category.id, String) == AutopilotCandidate.copy["subcategory_id"].astext

    async def _queued(self, *conditions, order_by, limit: int | None = None) -> list[QueuedCandidate]:
        C = AutopilotCandidate
        rows = await self.session.execute(
            select(C.id, C.asin, func.coalesce(C.parent_asin, AutopilotProduct.parent_asin).label("parent_asin"),
                   C.title_keys, C.brand, C.target, C.family, C.score, C.seller_id,
                   C.tested_at, C.origin, C.deal_id, C.max_price, Category.slug)
            .outerjoin(Category, self._chosen_category())
            .outerjoin(AutopilotProduct, AutopilotProduct.asin == C.asin)
            .where(*conditions).order_by(*order_by).limit(limit)
        )
        return [
            QueuedCandidate(
                id=r.id, asin=r.asin, parent_asin=r.parent_asin, title_keys=tuple(r.title_keys), brand=r.brand,
                target=r.target, family=r.family, score=r.score, seller_id=r.seller_id, tested_at=r.tested_at,
                kind=Kind(r.brand, product_types(r.slug, r.target)),
                deal_id=None if r.origin == FROM_SEARCH else r.deal_id,
                max_price=None if r.max_price is None else float(r.max_price),
            )
            for r in rows
        ]

    async def ready_groups(self, now: datetime) -> list[QueueGroup]:
        """Qué marcas y tipos hay en cola: pocas filas aunque la cola sea larga."""
        C = AutopilotCandidate
        rows = await self.session.execute(
            select(C.brand, C.target, Category.slug).distinct()
            .outerjoin(Category, self._chosen_category()).where(*self._ready(now))
        )
        return [QueueGroup(r.brand, r.target, r.slug) for r in rows]

    async def ready_candidates(self, now: datetime, *, without: Iterable[QueueGroup] = ()) -> list[QueuedCandidate]:
        """La cola entera, por puntuación, salvo los grupos que ahora no pueden salir.
        Sin tope: con uno, los mejores de una marca podían tapar a todos los demás."""
        C = AutopilotCandidate
        conditions = list(self._ready(now))
        if blocked := [(g.brand or "", g.target, g.slug or "") for g in without]:
            conditions.append(
                tuple_(func.coalesce(C.brand, ""), C.target, func.coalesce(Category.slug, "")).not_in(blocked)
            )
        return await self._queued(*conditions, order_by=(C.score.desc(), C.last_seen_at.desc()))

    async def tested_candidates(self, since: datetime) -> list[QueuedCandidate]:
        """Lo enviado a Admin en el modo prueba, lo último primero."""
        C = AutopilotCandidate
        return await self._queued(C.tested_at > since, order_by=(C.tested_at.desc(),), limit=TESTED_LIMIT)

    async def candidate(self, candidate_id: str) -> AutopilotCandidate | None:
        return (
            await self.session.execute(
                select(AutopilotCandidate).where(AutopilotCandidate.id == candidate_id)
                .execution_options(populate_existing=True)
            )
        ).scalar_one_or_none()

    async def update_candidate(self, candidate_id: str, **values) -> None:
        await self.session.execute(
            update(AutopilotCandidate).where(AutopilotCandidate.id == candidate_id)
            .values(**values, updated_at=datetime.now(timezone.utc))
            .execution_options(synchronize_session=False)
        )

    async def candidate_for(self, scheduled_deal_id: str) -> AutopilotCandidate | None:
        return (
            await self.session.execute(
                select(AutopilotCandidate).where(AutopilotCandidate.scheduled_deal_id == scheduled_deal_id)
                .execution_options(populate_existing=True)
            )
        ).scalar_one_or_none()

    async def reserved(self) -> list[tuple[str, ScheduledDealStatus | None, str | None]]:
        """(candidato, estado de su programación, origen); None si ya no existe."""
        rows = await self.session.execute(
            select(AutopilotCandidate.id, ScheduledDeal.status, ScheduledDeal.origin)
            .outerjoin(ScheduledDeal, ScheduledDeal.id == AutopilotCandidate.scheduled_deal_id)
            .where(AutopilotCandidate.status == RESERVED)
        )
        return [(r.id, r.status, r.origin) for r in rows]

    async def prune(self, now: datetime) -> None:
        old = now - timedelta(days=30)
        await self.session.execute(
            delete(AutopilotCandidate).where(
                AutopilotCandidate.status != RESERVED,
                AutopilotCandidate.last_seen_at < old,
                or_(AutopilotCandidate.not_before.is_(None), AutopilotCandidate.not_before < now),
            )
        )
        await self.session.execute(
            delete(AutopilotProduct).where(AutopilotProduct.last_seen_on < (now - timedelta(days=90)).date())
        )

    # ── Lo ya programado o publicado ────────────────────────────────────────

    @staticmethod
    def _reactivated_by_review():
        return select(PriceHistory.id).where(
            PriceHistory.listing_id == Deal.listing_id, PriceHistory.source == SOURCE_PRICE_CHECK,
            PriceHistory.observed_at == Deal.published_at,
        ).correlate(Deal).exists()

    @classmethod
    def _dated_by_review(cls):
        """¿Puso esa fecha de publicación la revisión diaria de precios? Al reactivar una
        ficha le pone la de ahora, la misma que apunta en el histórico y, si además la
        propone para la cola, anterior a `proposed_at`. No es una publicación."""
        C = AutopilotCandidate
        return or_(
            cls._reactivated_by_review(),
            select(C.id).where(C.deal_id == Deal.id, C.proposed_at >= Deal.published_at).correlate(Deal).exists(),
        )

    def _taken(self, now: datetime, repeat: timedelta, returned: bool = False):
        """Chollos que impiden publicar el mismo producto: programados (para
        cualquier fecha), publicados hace poco por cualquier vía y borradores a mano."""
        since = now - repeat
        in_web = [Deal.status.in_(["active", "expired"]), Deal.published_at >= since]
        # La fecha que pone la revisión al reactivar no es una publicación. Bloquearía a los
        # que vuelven y a los automáticos, que solo vuelven a los canales por la búsqueda.
        # A los del dueño, que ya tienen su sitio en la cola, la búsqueda no los adelanta.
        dated = self._dated_by_review()
        in_web.append(~dated if returned else ~and_(Deal.source == "auto", dated))
        return or_(
            Deal.status == "scheduled",
            and_(*in_web),
            and_(Deal.status == "draft", Deal.source.is_distinct_from("auto"), Deal.updated_at >= now - DRAFTS_SINCE),
            select(TelegramPublication.id)
            .where(TelegramPublication.deal_id == Deal.id, TelegramPublication.sent_at >= since).exists(),
            select(ScheduledDeal.id).where(
                ScheduledDeal.deal_id == Deal.id,
                or_(
                    ScheduledDeal.status == ScheduledDealStatus.SCHEDULED,
                    and_(ScheduledDeal.status == ScheduledDealStatus.PUBLISHED, ScheduledDeal.scheduled_at >= since),
                ),
            ).exists(),
        )

    async def taken_products(
        self, now: datetime, repeat: timedelta, *, exclude_deal_id: str | None = None,
        changed_since: datetime | None = None, returned: bool = False,
    ) -> ProductIndex:
        """`returned`: para los que vuelven. `changed_since`: solo lo que ha cambiado desde entonces, para repetir
        la comprobación sin volver a traerlo todo."""
        query = (
            select(Deal.external_id, Deal.title, Deal.brand, AutopilotProduct.parent_asin)
            .outerjoin(AutopilotProduct, AutopilotProduct.asin == func.upper(Deal.external_id))
            .where(self._taken(now, repeat, returned))
        )
        if exclude_deal_id:
            query = query.where(Deal.id != exclude_deal_id)
        if changed_since is not None:
            query = query.where(or_(
                Deal.updated_at >= changed_since,
                select(TelegramPublication.id)
                .where(TelegramPublication.deal_id == Deal.id, TelegramPublication.sent_at >= changed_since).exists(),
                select(ScheduledDeal.id)
                .where(ScheduledDeal.deal_id == Deal.id, ScheduledDeal.updated_at >= changed_since).exists(),
            ))
        return ProductIndex(_deal_ref(r) for r in await self.session.execute(query))

    async def taken_without_parent(self, now: datetime, repeat: timedelta, limit: int) -> list[str]:
        """ASIN de esos chollos cuyo producto padre aún no se ha consultado."""
        rows = await self.session.execute(
            select(func.upper(Deal.external_id)).distinct()
            .outerjoin(AutopilotProduct, AutopilotProduct.asin == func.upper(Deal.external_id))
            .where(
                self._taken(now, repeat),
                func.upper(Deal.external_id).op("~")("^[A-Z0-9]{10}$"),
                AutopilotProduct.parent_asin.is_(None),
            )
            .limit(limit)
        )
        return list(rows.scalars())

    async def last_published_at(self) -> datetime | None:
        """Última publicación en Telegram, a mano o automática."""
        sent = (await self.session.execute(select(func.max(TelegramPublication.sent_at)))).scalar()
        scheduled = (await self.session.execute(
            select(func.max(ScheduledDeal.scheduled_at)).where(ScheduledDeal.status == ScheduledDealStatus.PUBLISHED)
        )).scalar()
        return max((m for m in (sent, scheduled) if m is not None), default=None)

    async def kind_of_scheduled(self, scheduled_deal_id: str) -> Kind | None:
        found = await self._queued(
            AutopilotCandidate.scheduled_deal_id == scheduled_deal_id, order_by=(AutopilotCandidate.id,), limit=1
        )
        return found[0].kind if found else None

    async def kinds_around(
        self, start: datetime, end: datetime, *, exclude_deal_id: str | None = None
    ) -> list[Kind]:
        """Marca y tipo de lo que ha salido o saldrá entre esas horas, manual o no.

        No cuentan las fichas que reactiva sola la revisión diaria de precios."""
        Sub, C = aliased(Category), AutopilotCandidate
        query = (
            select(func.coalesce(func.nullif(Deal.brand, ""), C.brand).label("brand"), Sub.slug, C.target)
            .select_from(Deal)
            .outerjoin(Sub, Sub.id == Deal.subcategory_id)
            .outerjoin(C, C.asin == func.upper(Deal.external_id))
            .where(or_(
                and_(
                    Deal.status.in_(["active", "expired"]), Deal.published_at > start, Deal.published_at < end,
                    ~self._dated_by_review(),
                ),
                select(TelegramPublication.id).where(
                    TelegramPublication.deal_id == Deal.id, TelegramPublication.sent_at > start,
                    TelegramPublication.sent_at < end,
                ).exists(),
                select(ScheduledDeal.id).where(
                    ScheduledDeal.deal_id == Deal.id, ScheduledDeal.scheduled_at > start,
                    ScheduledDeal.scheduled_at < end,
                    ScheduledDeal.status.in_([ScheduledDealStatus.SCHEDULED, ScheduledDealStatus.PUBLISHED]),
                ).exists(),
            ))
        )
        if exclude_deal_id:
            query = query.where(Deal.id != exclude_deal_id)
        return [Kind(r.brand, product_types(r.slug, r.target)) for r in await self.session.execute(query)]

    async def recent_publications(self, limit: int) -> list[Publication]:
        return await self._publications(
            TelegramPublication, TelegramPublication.sent_at, order_by=TelegramPublication.sent_at.desc(), limit=limit
        )

    async def next_manual(self, after: datetime) -> Publication | None:
        """La primera manual programada después de esa hora."""
        found = await self._publications(
            ScheduledDeal, ScheduledDeal.scheduled_at,
            ScheduledDeal.status == ScheduledDealStatus.SCHEDULED, ScheduledDeal.origin == ORIGIN_MANUAL,
            ScheduledDeal.scheduled_at > after, order_by=ScheduledDeal.scheduled_at, limit=1,
        )
        return found[0] if found else None

    async def _publications(self, source, at, *conditions, order_by, limit: int) -> list[Publication]:
        Sub, C = aliased(Category), AutopilotCandidate
        rows = await self.session.execute(
            select(at.label("at"), Category.slug.label("family"), Deal.brand, Sub.slug, C.target)
            .select_from(source)
            .join(Deal, Deal.id == source.deal_id)
            .outerjoin(Category, Category.id == Deal.category_id)
            .outerjoin(Sub, Sub.id == Deal.subcategory_id)
            .outerjoin(C, C.asin == func.upper(Deal.external_id))
            .where(*conditions).order_by(order_by).limit(limit)
        )
        return [Publication(r.at, r.family, Kind(r.brand, product_types(r.slug, r.target))) for r in rows]

    async def manual_times(self, start: datetime, end: datetime) -> list[datetime]:
        rows = await self.session.execute(
            select(ScheduledDeal.scheduled_at).where(
                ScheduledDeal.status == ScheduledDealStatus.SCHEDULED,
                ScheduledDeal.origin == ORIGIN_MANUAL,
                ScheduledDeal.scheduled_at > start,
                ScheduledDeal.scheduled_at < end,
            )
        )
        return list(rows.scalars())

    async def has_pending_auto(self) -> bool:
        return (await self.session.execute(
            select(ScheduledDeal.id).where(
                ScheduledDeal.status == ScheduledDealStatus.SCHEDULED, ScheduledDeal.origin == ORIGIN_AUTO
            ).limit(1)
        )).first() is not None

    async def reusable_deal_id(self, asin: str) -> str | None:
        """Ficha del mismo ASIN que ya está en la web, con oferta o sin ella."""
        return (await self.session.execute(
            select(Deal.id)
            .where(func.upper(Deal.external_id) == asin, Deal.status.in_(["active", "expired"]))
            .order_by((Deal.status == "active").desc(), Deal.published_at.desc())
            .limit(1)
        )).scalar()

    # ── Catálogos ───────────────────────────────────────────────────────────

    async def categories(self) -> list[CategoryNode]:
        rows = await self.session.execute(
            select(Category.id, Category.name, Category.slug, Category.parent_id).where(Category.is_active.is_(True))
        )
        return [CategoryNode(str(r.id), r.name, r.slug, str(r.parent_id) if r.parent_id else None) for r in rows]

    async def amazon_store(self) -> tuple[str, str] | None:
        row = (await self.session.execute(select(Store.id, Store.name).where(Store.slug == "amazon"))).first()
        return (str(row.id), row.name) if row else None

    async def published_today(self, start: datetime) -> int:
        return (await self.session.execute(
            select(func.count()).select_from(ScheduledDeal).where(
                ScheduledDeal.origin == ORIGIN_AUTO,
                ScheduledDeal.status == ScheduledDealStatus.PUBLISHED,
                ScheduledDeal.scheduled_at >= start,
            )
        )).scalar_one()

    async def claim_incident(self, now: datetime, *, stale_before: datetime | None = None) -> bool:
        """True para quien debe avisar (uno solo, aunque haya varios procesos)."""
        conditions = [
            AutopilotState.id == 1, AutopilotState.mode == MODE_LIVE, AutopilotState.incident_alerted_at.is_(None)
        ]
        if stale_before is not None:
            conditions.append(AutopilotState.heartbeat_at < stale_before)
        claimed = await self.session.execute(
            update(AutopilotState).where(*conditions).values(incident_alerted_at=now)
            .returning(AutopilotState.id).execution_options(synchronize_session=False)
        )
        return claimed.first() is not None
