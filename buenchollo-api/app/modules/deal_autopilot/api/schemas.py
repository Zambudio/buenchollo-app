from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


class ModeUpdate(BaseModel):
    mode: Literal["off", "test", "live"]


class BrandsUpdate(BaseModel):
    """`brands` nulo: volver a la lista de fábrica."""

    brands: list[Annotated[str, Field(max_length=80)]] | None = Field(max_length=1000)


class QueueItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    asin: str
    title: str
    brand: str | None
    family: str
    price: float
    previous_price: float
    discount_pct: int
    score: float
    origin: Literal["search", "returned", "unsent"]
    last_published_at: datetime | None


class FilterCount(BaseModel):
    reason: str
    total: int
    only_this: int


class FilterSummary(BaseModel):
    seen: int
    passed: int
    filters: list[FilterCount]


class AutopilotStatus(BaseModel):
    mode: Literal["off", "test", "live"]
    mode_changed_at: datetime | None
    missing: list[str]
    interval_minutes: int
    start_hour: int
    end_hour: int
    min_discount: float
    min_discount_expensive: float
    expensive_from: float
    max_discount: float
    min_price: float
    similar_hours: int
    queue_size: int
    queue: list[QueueItem]
    published_today: int
    last_published_at: datetime | None
    amazon_calls: int
    amazon_limit: int
    amazon_paused_until: datetime | None
    test_sent: int
    test_limit: int
    last_discovery_at: datetime | None
    heartbeat_at: datetime | None
    failing_since: datetime | None
    last_failure: str | None
    last_failure_at: datetime | None
    filter_days: int
    filters: FilterSummary
    brands: list[str]
    custom_brands: bool
