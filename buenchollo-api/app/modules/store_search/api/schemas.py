from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

StoreStatus = Literal["ok", "empty", "limit", "unavailable"]


class StoreSearchRequest(BaseModel):
    query: str = Field(max_length=500)


class SearchAvailability(BaseModel):
    enabled: bool


class ClickRequest(BaseModel):
    store: str = Field(max_length=40)
    url: str = Field(max_length=2048)
    token: str = Field(max_length=64)


class AmazonOffer(BaseModel):
    title: str
    url: str
    click_token: str
    new_price: Decimal | None
    used_price: Decimal | None
    # `new_price` es entonces el precio reacondicionado.
    refurbished: bool
    image_url: str | None


class AmazonBlock(BaseModel):
    status: StoreStatus
    checked_at: datetime | None
    offers: list[AmazonOffer]


class OtherStore(BaseModel):
    key: str
    name: str
    status: StoreStatus | Literal["incomplete"]
    updated_at: datetime | None


class OtherOffer(BaseModel):
    store: str
    store_name: str
    title: str
    url: str
    click_token: str
    price: Decimal
    # Se suma al precio: 0 si es gratis, null si la tienda no lo dice.
    shipping: Decimal | None
    in_stock: bool | None
    refurbished: bool
    # La web avisa de que la disponibilidad y el envío hay que confirmarlos en la tienda.
    unconfirmed: bool
    updated_at: datetime | None


class StoreSearchResponse(BaseModel):
    query: str
    amazon: AmazonBlock
    stores: list[OtherStore]
    # Primero el producto buscado y lo disponible; después, por precio con envío. Nunca incluye nada de Amazon.
    offers: list[OtherOffer]
