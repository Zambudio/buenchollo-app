from datetime import datetime, timezone
from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from app.modules.alerts.domain.models import Alert
from app.modules.alerts.application.matching import matches_alert
from app.modules.deals.domain.models import Deal

# Clave de `pg_advisory_xact_lock` que serializa los avisos de alertas.
_NOTICE_LOCK = 0x0BC7_A1E7
# Menos que `command_timeout`: ese corta la conexión, y con ella se perdería la publicación.
_NOTICE_LOCK_TIMEOUT = "10s"


class AlertRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_by_user(self, user_id: str) -> list[Alert]:
        result = await self.db.execute(
            select(Alert)
            .where(Alert.user_id == user_id)
            .options(selectinload(Alert.category), selectinload(Alert.store))
            .order_by(Alert.created_at.desc())
        )
        return list(result.scalars().all())

    async def count_by_user(self, user_id: str) -> int:
        result = await self.db.execute(
            select(func.count()).select_from(Alert).where(Alert.user_id == user_id)
        )
        return int(result.scalar() or 0)

    async def get_by_id(self, alert_id: str, user_id: str) -> Alert | None:
        result = await self.db.execute(
            select(Alert)
            .where(Alert.id == alert_id, Alert.user_id == user_id)
            .options(selectinload(Alert.category), selectinload(Alert.store))
        )
        return result.scalar_one_or_none()

    async def create(self, user_id: str, data: dict) -> Alert:
        alert = Alert(user_id=user_id, **data)
        self.db.add(alert)
        await self.db.flush()
        return await self.get_by_id(alert.id, user_id)

    async def update(self, alert: Alert, data: dict) -> Alert:
        for k, v in data.items():
            setattr(alert, k, v)
        await self.db.flush()
        return await self.get_by_id(alert.id, alert.user_id)

    async def delete(self, alert: Alert) -> None:
        await self.db.delete(alert)
        await self.db.flush()

    # ── Matching ──────────────────────────────────────────────────────────────

    async def get_matching_for_deal(self, deal: Deal) -> list[Alert]:
        """Devuelve las alertas activas con notify_in_app=True que coinciden con el deal.

        El repositorio recupera todos los candidatos; el matching es una decisión
        de negocio y delega en `matching.matches_alert` (capa application)."""
        result = await self.db.execute(
            select(Alert).where(Alert.is_active.is_(True), Alert.notify_in_app.is_(True))
            .order_by(Alert.created_at, Alert.id)
        )
        candidates = list(result.scalars().all())
        return [a for a in candidates if matches_alert(a, deal)]

    def savepoint(self):
        return self.db.begin_nested()

    async def lock_notices(self) -> None:
        """Turno único para avisar, hasta el fin de la transacción: quien lo tiene ve lo que
        han avisado los demás. Después de pedirlo no se deben tocar filas de otros chollos."""
        await self.db.execute(text(f"SET LOCAL lock_timeout = '{_NOTICE_LOCK_TIMEOUT}'"))
        await self.db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _NOTICE_LOCK})
        await self.db.execute(text("SET LOCAL lock_timeout = DEFAULT"))

    async def mark_triggered(self, alerts: list[Alert]) -> None:
        """Se salta las que otro proceso está marcando ahora: les pone la misma hora, y
        esperarlo podría bloquear a los dos."""
        free = select(Alert.id).where(Alert.id.in_([alert.id for alert in alerts])).with_for_update(skip_locked=True)
        await self.db.execute(
            update(Alert).where(Alert.id.in_(free)).values(last_triggered_at=datetime.now(timezone.utc))
            .execution_options(synchronize_session="fetch")
        )
