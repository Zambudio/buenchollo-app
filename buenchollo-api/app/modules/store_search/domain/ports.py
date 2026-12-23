"""Puerto común de las tiendas. Añadir una (o un proveedor de precios) es escribir
otra clase que lo cumpla y ponerla en `factory.py`."""

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Protocol

OK, EMPTY, LIMIT, UNAVAILABLE = "ok", "empty", "limit", "unavailable"
# Nada que enseñar, pero sin haber podido mirarlo todo: no se puede decir que no lo tiene.
INCOMPLETE = "incomplete"


@dataclass(frozen=True)
class StoreOffer:
    title: str
    url: str
    # Precio nuevo más bajo (o reacondicionado, si `refurbished`); None si solo hay usado.
    price: Decimal | None = None
    used_price: Decimal | None = None
    in_stock: bool | None = None
    # Gastos de envío que se suman al precio: 0 si es gratis, None si la tienda no lo dice.
    shipping: Decimal | None = None
    refurbished: bool = False
    # Lo buscado y no un recambio o un accesorio suyo: va delante aunque cueste más.
    main: bool = False
    # La tienda no permite dar por ciertos la disponibilidad ni el envío: se avisa en cada artículo.
    unconfirmed: bool = False
    image_url: str | None = None
    # Hora del precio de este artículo, si la tienda la da por artículo.
    updated_at: datetime | None = None


@dataclass(frozen=True)
class StoreResult:
    key: str
    name: str
    status: str
    # Hora del dato de precio, no la de la consulta.
    updated_at: datetime | None = None
    offers: list[StoreOffer] = field(default_factory=list)


class StoreSource(Protocol):
    key: str
    name: str

    async def search(self, query: str) -> StoreResult:
        """`query` ya está validada y normalizada (`domain/query.py`)."""
        ...
