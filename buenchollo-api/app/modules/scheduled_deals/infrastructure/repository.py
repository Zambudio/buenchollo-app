from datetime import datetime

from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.modules.deals.domain.models import Deal
from app.modules.scheduled_deals.domain.exceptions import DealAlreadyScheduled
from app.modules.scheduled_deals.domain.models import ScheduledDeal, ScheduledDealStatus

# UniqueConstraint("deal_id") sin nombre explícito: Postgres lo llama así.
DEAL_UNIQUE_CONSTRAINT = "scheduled_deals_deal_id_key"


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
                ScheduledDeal.status == ScheduledDealStatus.SCHEDULED
            )
        )
        return result.scalar_one_or_none()

    async def get_pending_ids_until(self, horizon: datetime) -> list[str]:
        result = await self.session.execute(
            select(ScheduledDeal.id)
            .where(
                ScheduledDeal.status == ScheduledDealStatus.SCHEDULED,
                ScheduledDeal.scheduled_at <= horizon,
            )
            .order_by(ScheduledDeal.scheduled_at.asc())
        )
        return list(result.scalars().all())

    async def lock_pending(self, scheduled_id: str) -> ScheduledDeal | None:
        """Bloquea la programación si sigue pendiente; None si otro proceso ya
        la tiene bloqueada (SKIP LOCKED) o ha dejado de estar pendiente."""
        result = await self.session.execute(
            self._base_query()
            .where(
                ScheduledDeal.id == scheduled_id,
                ScheduledDeal.status == ScheduledDealStatus.SCHEDULED,
            )
            .with_for_update(skip_locked=True)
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
