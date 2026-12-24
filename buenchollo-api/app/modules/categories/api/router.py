"""Endpoints del módulo categories.

El CRUD de administración sigue delegando directamente en el repositorio; las
reglas (resumen de la página «Categorías», portadas y edición desde el panel)
viven en `application/`.
"""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.audit import audit_log
from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.modules.categories.application.admin_service import CategoryAdminService
from app.modules.categories.application.cover_service import CategoryCoverService
from app.modules.categories.application.overview_service import CategoryOverviewService
from app.modules.categories.domain.exceptions import CategoryNotFound
from app.modules.categories.infrastructure.factory import build_cover_service
from app.modules.categories.infrastructure.repository import CategoryRepository
from app.modules.categories.api.schemas import (
    CategoryAdminResponse,
    CategoryAdminUpdate,
    CategoryCreate,
    CategoryOverviewResponse,
    CategoryResponse,
    CoverRefreshResponse,
)
from app.modules.categories.domain.models import Category
from app.core.security import require_admin

router = APIRouter(prefix="/categories", tags=["categories"])

def get_category_repository(db: AsyncSession = Depends(get_db)) -> CategoryRepository:
    return CategoryRepository(db)

@router.get("", response_model=list[CategoryResponse])
async def list_categories(
    has_deals: bool = Query(False),
    repo: CategoryRepository = Depends(get_category_repository),
) -> list[CategoryResponse]:
    """Retrieve active categories. Con has_deals=true solo devuelve las que tienen deals activos."""
    if has_deals:
        return await repo.get_with_active_deals()
    return await repo.get_all_active()

def get_overview_service(db: AsyncSession = Depends(get_db)) -> CategoryOverviewService:
    return CategoryOverviewService(CategoryRepository(db))


def get_cover_service(
    db: AsyncSession = Depends(get_db), settings: Settings = Depends(get_settings)
) -> CategoryCoverService:
    return build_cover_service(db, settings)


@router.get("/overview", response_model=list[CategoryOverviewResponse])
async def categories_overview(
    service: CategoryOverviewService = Depends(get_overview_service),
) -> list[CategoryOverviewResponse]:
    """Categorías activas con foto, chollos activos, mayor descuento y sus tres
    mejores chollos: todo lo que necesita la página «Categorías» en una llamada."""
    return await service.get()

@router.get("/{slug}", response_model=CategoryResponse)
async def get_category_by_slug(
    slug: str,
    repo: CategoryRepository = Depends(get_category_repository)
) -> CategoryResponse:
    """Retrieve a category by its slug."""
    category = await repo.get_by_slug(slug)
    if not category:
        raise CategoryNotFound()
    return category

@router.get("/admin/all", response_model=list[CategoryAdminResponse])
async def get_all_admin_categories(
    repo: CategoryRepository = Depends(get_category_repository),
    current_user = Depends(require_admin)
) -> list[CategoryAdminResponse]:
    """Admin: Retrieve all categories (including inactive)."""
    return await repo.get_all_admin()

@router.post("/admin", response_model=CategoryResponse)
async def create_category(
    category_in: CategoryCreate,
    db: AsyncSession = Depends(get_db),
    repo: CategoryRepository = Depends(get_category_repository),
    current_user = Depends(require_admin),
) -> CategoryResponse:
    """Admin: Create a new category."""
    new_category = Category(**category_in.model_dump())
    created = await repo.create(new_category)
    await audit_log(
        db,
        user_id=str(current_user.id),
        action="category.create",
        target_type="category",
        target_id=str(created.id),
        payload={"name": created.name, "slug": created.slug, "parent_id": created.parent_id},
    )
    return created

@router.delete("/admin/{category_id}", status_code=204)
async def delete_category(
    category_id: str,
    db: AsyncSession = Depends(get_db),
    repo: CategoryRepository = Depends(get_category_repository),
    current_user = Depends(require_admin),
):
    """Admin: Delete a category."""
    category = await repo.get_by_id(category_id)
    if not category:
        raise CategoryNotFound()
    await repo.delete(category)
    await audit_log(
        db,
        user_id=str(current_user.id),
        action="category.delete",
        target_type="category",
        target_id=category_id,
        payload={"name": category.name, "slug": category.slug},
    )


@router.patch("/admin/{category_id}", response_model=CategoryAdminResponse)
async def update_category(
    category_id: str,
    payload: CategoryAdminUpdate,
    db: AsyncSession = Depends(get_db),
    repo: CategoryRepository = Depends(get_category_repository),
    covers: CategoryCoverService = Depends(get_cover_service),
    current_user = Depends(require_admin),
) -> CategoryAdminResponse:
    """Admin: editar la intro SEO y la portada (fijarla a mano o volver a la automática)."""
    fields = payload.model_fields_set
    category = await CategoryAdminService(repo, covers).update(
        category_id,
        description=payload.description,
        cover_image_url=payload.cover_image_url,
        cover_mode=payload.cover_mode,
        fields=fields,
    )
    await audit_log(
        db,
        user_id=str(current_user.id),
        action="category.update",
        target_type="category",
        target_id=category_id,
        payload={"fields": sorted(fields)},
    )
    return category


@router.post("/admin/covers/refresh", response_model=CoverRefreshResponse)
async def refresh_category_covers(
    covers: CategoryCoverService = Depends(get_cover_service),
    db: AsyncSession = Depends(get_db),
    current_user = Depends(require_admin),
) -> CoverRefreshResponse:
    """Admin: refrescar ya las portadas (incluye buscar foto en Amazon a las que no tienen)."""
    return await covers.refresh(db.commit)
