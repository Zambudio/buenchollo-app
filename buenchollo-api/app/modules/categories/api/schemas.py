from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

class CategoryBase(BaseModel):
    name: str
    slug: str
    icon: str | None = None
    display_order: int = 0
    is_active: bool = True

class CategoryResponse(CategoryBase):
    id: str
    parent_id: str | None = None
    description: str | None = None
    cover_image_url: str | None = None
    model_config = ConfigDict(from_attributes=True)

class CategoryAdminResponse(CategoryResponse):
    cover_source: str | None = None

class CategoryCreate(CategoryBase):
    parent_id: str | None = None


class CategoryAdminUpdate(BaseModel):
    """Edición desde el panel: intro SEO y portada. `cover_mode="auto"` devuelve
    la portada al refresco automático; una `cover_image_url` la fija a mano."""

    description: str | None = Field(default=None, max_length=600)
    cover_image_url: str | None = Field(default=None, max_length=1000)
    cover_mode: Literal["auto"] | None = None

    @field_validator("cover_image_url")
    @classmethod
    def _https(cls, value: str | None) -> str | None:
        if value is not None and not value.startswith("https://"):
            raise ValueError("La portada debe ser una URL https")
        return value


class OverviewDealResponse(BaseModel):
    title: str
    slug: str
    image_url: str | None
    current_price: float | None
    previous_price: float | None
    discount_percentage: int | None
    store_name: str | None
    price_reference_type: str | None = None
    model_config = ConfigDict(from_attributes=True)


class CategoryOverviewResponse(BaseModel):
    id: str
    name: str
    slug: str
    parent_id: str | None
    display_order: int
    intro: str | None
    cover_image_url: str | None
    cover_is_manual: bool = False
    icon: str | None = None
    active_count: int
    max_discount: int | None
    # Chollos activos más fichas «Sin oferta».
    catalog_count: int
    top_deals: list[OverviewDealResponse]
    model_config = ConfigDict(from_attributes=True)


class CoverRefreshResponse(BaseModel):
    from_deals: int
    from_amazon: int
    still_missing: list[str]
