"""Endpoints del módulo notifications.

NOTA arquitectónica (F2.5, 2026-05-27):
Notifications no tiene capa `application/` a propósito. Los endpoints
(listar, contar no leídas, marcar como leídas y ver los chollos de un
agrupado) son consultas directas al repositorio sin reglas de negocio. La creación de
notificaciones la hace `AlertMatcher` en el módulo `alerts/application/`
cuando un deal coincide con una alerta — ese es el único lugar donde
existe lógica, también el tope diario y el aviso agrupado (ADR-035).

Si en el futuro se añaden funcionalidades como prioridades, push o
topes para otros tipos de aviso, extraer `NotificationService`
siguiendo el patrón de `users/application/user_service.py`.
"""
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.database import get_db
from app.core.security import get_current_user
from app.modules.deals.api.schemas import DealCardResponse
from app.modules.deals.infrastructure.repository import DealRepository
from app.modules.notifications.api.schemas import NotificationOut
from app.modules.notifications.infrastructure.repository import NotificationRepository

router = APIRouter(prefix="/notifications", tags=["notifications"])


def _repo(db: AsyncSession = Depends(get_db)) -> NotificationRepository:
    return NotificationRepository(db)


@router.get("", response_model=list[NotificationOut])
async def list_notifications(
    limit: int = Query(50, ge=1, le=100),
    current_user=Depends(get_current_user),
    repo: NotificationRepository = Depends(_repo),
):
    return await repo.get_by_user(str(current_user.id), limit=limit)


@router.get("/unread-count")
async def get_unread_count(
    current_user=Depends(get_current_user),
    repo: NotificationRepository = Depends(_repo),
) -> dict[str, int]:
    return {"count": await repo.count_unread(str(current_user.id))}


@router.get("/{notification_id}/deals", response_model=list[DealCardResponse])
async def list_grouped_deals(
    notification_id: UUID,
    current_user=Depends(get_current_user),
    repo: NotificationRepository = Depends(_repo),
    db: AsyncSession = Depends(get_db),
):
    """Los chollos de un aviso agrupado que siguen a la vista."""
    ids = await repo.grouped_deal_ids(str(current_user.id), str(notification_id))
    return await DealRepository(db).get_visible_by_ids(ids)


@router.post("/mark-read", status_code=status.HTTP_204_NO_CONTENT)
async def mark_notifications_read(
    current_user=Depends(get_current_user),
    repo: NotificationRepository = Depends(_repo),
):
    await repo.mark_unread_as_read(str(current_user.id))


@router.post("/{notification_id}/mark-read", status_code=status.HTTP_204_NO_CONTENT)
async def mark_notification_read(
    notification_id: str,
    current_user=Depends(get_current_user),
    repo: NotificationRepository = Depends(_repo),
):
    await repo.mark_one_as_read(str(current_user.id), notification_id)
