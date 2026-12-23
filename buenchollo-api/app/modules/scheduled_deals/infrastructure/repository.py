from datetime import datetime

from sqlalchemy import func, or_, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.modules.deals.domain.models import Deal
from app.modules.scheduled_deals.domain.exceptions import DealAlreadyScheduled
from app.modules.scheduled_deals.domain.models import (
    ORIGIN_AUTO,
    ORIGIN_MANUAL,
    ScheduledDeal,
    ScheduledDealStatus,
)

# UniqueConstraint("deal_id") sin nombre explícito: Postgres lo llama así.
DEAL_UNIQUE_CONSTRAINT = "scheduled_deals_deal_id_key"
# Clave de `pg_advisory_xact_lock` que serializa programar, editar y reservar.
_SCHEDULE_LOCK = 4_202_612_22


def _is_deal_conflict(exc: IntegrityError) -> bool:
    orig = exc.orig
    names = {
        getattr(orig, "constraint_name", None),
        getattr(getattr(orig, "__cause__", None), "constraint_name", None),
    }
    return DEAL_UNIQUE_CONSTRAINT in names or DEAL_UNIQUE_CONSTRAINT in str(orig)


class ScheduledDealRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    @staticmethod
    def _base_query():
        return select(ScheduledDeal).options(
            # La tienda del chollo: icono del enlace y tarjeta de oferta al publicar.
            selectinload(ScheduledDeal.deal).selectinload(Deal.store),
            selectinload(ScheduledDeal.category),
        )

    async def list_between(self, start: datetime, end: datetime) -> list[ScheduledDeal]:
        result = await self.session.execute(
            self._base_query()
            .where(ScheduledDeal.scheduled_at >= start, ScheduledDeal.scheduled_at < end)
            .order_by(ScheduledDeal.scheduled_at.asc())
        )
        return list(result.scalars().all())

    async def get_by_id(self, scheduled_id: str) -> ScheduledDeal | None:
        result = await self.session.execute(
            self._base_query().where(ScheduledDeal.id == scheduled_id)
        )
        return result.scalars().first()

    async def get_by_deal_id(self, deal_id: str) -> ScheduledDeal | None:
        result = await self.session.execute(
            self._base_query().where(ScheduledDeal.deal_id == deal_id)
        )
        return result.scalars().first()

    async def get_latest_pending_scheduled_at(self) -> datetime | None:
        result = await self.session.execute(
            select(func.max(ScheduledDeal.scheduled_at)).where(
                ScheduledDeal.status == ScheduledDealStatus.SCHEDULED,
                ScheduledDeal.origin == ORIGIN_MANUAL,
            )
        )
        return result.scalar_one_or_none()

    async def get_pending_ids_until(self, horizon: datetime) -> list[str]:
        result = await self.session.execute(
            select(ScheduledDeal.id)
            .where(
                ScheduledDeal.status == ScheduledDealStatus.SCHEDULED,
                ScheduledDeal.claimed_at.is_(None),
                ScheduledDeal.scheduled_at <= horizon,
            )
            .order_by(ScheduledDeal.scheduled_at.asc())
        )
        return list(result.scalars().all())

    async def lock_pending(self, scheduled_id: str) -> ScheduledDeal | None:
        """Bloquea la programación si sigue pendiente; None si otro proceso ya
        la tiene bloqueada (SKIP LOCKED) o reservada para enviarla, o si ha
        dejado de estar pendiente."""
        result = await self.session.execute(
            self._base_query()
            .where(
                ScheduledDeal.id == scheduled_id,
                ScheduledDeal.status == ScheduledDealStatus.SCHEDULED,
                ScheduledDeal.claimed_at.is_(None),
            )
            .with_for_update(skip_locked=True)
            # Puede estar ya cargada en la sesión: se necesita lo confirmado por otros.
            .execution_options(populate_existing=True)
        )
        return result.scalars().first()

    async def lock_schedule(self) -> None:
        """Turno único, hasta el fin de la transacción, para programar, editar
        y reservar. Se pide siempre antes de bloquear ninguna fila."""
        await self.session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _SCHEDULE_LOCK})

    async def get_unconfirmed_ids(self, claimed_before: datetime) -> list[str]:
        """Reservadas para enviar hace tiempo y que nunca se cerraron: el
        proceso cayó a mitad y no se sabe si llegaron a salir."""
        result = await self.session.execute(
            select(ScheduledDeal.id).where(
                ScheduledDeal.status == ScheduledDealStatus.SCHEDULED,
                ScheduledDeal.claimed_at < claimed_before,
            )
        )
        return list(result.scalars().all())

    async def lock_unconfirmed(self, scheduled_id: str) -> ScheduledDeal | None:
        """Bloquea una de ellas; None si otro proceso la tiene o ya la cerró."""
        result = await self.session.execute(
            self._base_query()
            .where(
                ScheduledDeal.id == scheduled_id,
                ScheduledDeal.status == ScheduledDealStatus.SCHEDULED,
                ScheduledDeal.claimed_at.is_not(None),
            )
            .with_for_update(skip_locked=True, of=ScheduledDeal)
            .execution_options(populate_existing=True)
        )
        return result.scalars().first()

    async def pending_auto_by_asin(self, asin: str) -> ScheduledDeal | None:
        """Programación automática de ese producto, todavía sin enviar."""
        result = await self.session.execute(
            self._base_query()
            .where(
                func.upper(ScheduledDeal.asin) == asin.upper(),
                ScheduledDeal.origin == ORIGIN_AUTO,
                ScheduledDeal.status == ScheduledDealStatus.SCHEDULED,
                ScheduledDeal.claimed_at.is_(None),
            )
            .with_for_update(of=ScheduledDeal)
        )
        return result.scalars().first()

    async def claim_overdue(self, cutoff: datetime, now: datetime):
        """Marca como avisadas las programaciones pendientes con hora anterior a
        `cutoff` de las que aún no se avisó y las devuelve (título y hora).

        Una sola sentencia: si dos procesos la lanzan a la vez, la fila bloqueada
        por el primero ya no cumple la condición para el segundo. Una
        programación reprogramada después del aviso vuelve a contar."""
        result = await self.session.execute(
            update(ScheduledDeal)
            .where(
                ScheduledDeal.status == ScheduledDealStatus.SCHEDULED,
                ScheduledDeal.scheduled_at <= cutoff,
                # Enviada hace poco y todavía comprobándose: no va con retraso.
                or_(ScheduledDeal.claimed_at.is_(None), ScheduledDeal.claimed_at <= cutoff),
                # Las automáticas tienen su propia vigilancia (deal_autopilot).
                ScheduledDeal.origin == ORIGIN_MANUAL,
                or_(
                    ScheduledDeal.overdue_notified_at.is_(None),
                    ScheduledDeal.overdue_notified_at < ScheduledDeal.scheduled_at,
                ),
            )
            # Sin tocar `updated_at` (onupdate): avisar no es editar la programación.
            .values(overdue_notified_at=now, updated_at=ScheduledDeal.updated_at)
            .returning(ScheduledDeal.title, ScheduledDeal.scheduled_at)
            .execution_options(synchronize_session=False)
        )
        return sorted(result.all(), key=lambda row: row.scheduled_at)

    async def create(self, scheduled: ScheduledDeal) -> ScheduledDeal:
        """Un chollo solo tiene una fila de programación: si otra petición la
        ha creado a la vez, es una programación duplicada, no un error 500."""
        self.session.add(scheduled)
        try:
            await self.session.flush()
        except IntegrityError as exc:
            if not _is_deal_conflict(exc):
                raise
            raise DealAlreadyScheduled() from exc
        return scheduled

    async def update(self, scheduled: ScheduledDeal) -> ScheduledDeal:
        await self.session.flush()
        # ``updated_at`` usa ``onupdate=func.now()``. SQLAlchemy expira ese
        # atributo tras el flush y Pydantic intentaba recargarlo de forma
        # síncrona al construir la respuesta, provocando MissingGreenlet/500.
        await self.session.refresh(scheduled, attribute_names=["updated_at"])
        return scheduled

    async def delete(self, scheduled: ScheduledDeal) -> None:
        await self.session.delete(scheduled)
        await self.session.flush()
