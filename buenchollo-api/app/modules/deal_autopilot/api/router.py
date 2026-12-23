from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import audit_log
from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.security import require_admin
from app.modules.deal_autopilot.api.schemas import AutopilotStatus, BrandsUpdate, ModeUpdate
from app.modules.deal_autopilot.application.admin_service import AutopilotAdminService
from app.modules.deal_autopilot.infrastructure.repository import AutopilotRepository

router = APIRouter(prefix="/autopilot", tags=["autopilot"])


def get_service(
    db: AsyncSession = Depends(get_db), settings: Settings = Depends(get_settings)
) -> AutopilotAdminService:
    return AutopilotAdminService(AutopilotRepository(db), settings)


@router.get("/admin/status", response_model=AutopilotStatus)
async def get_status(service: AutopilotAdminService = Depends(get_service), _auth=Depends(require_admin)):
    return await service.status(datetime.now(timezone.utc))


@router.put("/admin/mode", response_model=AutopilotStatus)
async def set_mode(
    payload: ModeUpdate,
    db: AsyncSession = Depends(get_db),
    service: AutopilotAdminService = Depends(get_service),
    current_user=Depends(require_admin),
):
    now = datetime.now(timezone.utc)
    await service.set_mode(payload.mode, str(current_user.id), now)
    await audit_log(
        db, user_id=str(current_user.id), action="autopilot.mode", target_type="autopilot", target_id="1",
        payload={"mode": payload.mode},
    )
    return await service.status(now)


@router.put("/admin/brands", response_model=AutopilotStatus)
async def set_brands(
    payload: BrandsUpdate,
    db: AsyncSession = Depends(get_db),
    service: AutopilotAdminService = Depends(get_service),
    current_user=Depends(require_admin),
):
    await service.set_brands(payload.brands)
    await audit_log(
        db, user_id=str(current_user.id), action="autopilot.brands", target_type="autopilot", target_id="1",
        payload={"brands": len(payload.brands) if payload.brands is not None else "de fábrica"},
    )
    return await service.status(datetime.now(timezone.utc))
