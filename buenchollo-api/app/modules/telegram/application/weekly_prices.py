"""Precio de ahora de los candidatos del resumen semanal.

La revisión diaria pasa de madrugada y el resumen sale de noche: se vuelve a consultar
Amazon, como en lo programado (ADR-034). Aquí no se toca ninguna ficha."""

import logging
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Protocol

from app.core.discount import DiscountTooLow, ensure_discount, shown_discount
from app.modules.products.application.preview_product_from_url import ProductDataMissingError
from app.modules.products.domain.entities import ProductPreview
from app.modules.products.infrastructure.amazon_client import is_amazon_url

logger = logging.getLogger(__name__)


class PriceSource(Protocol):
    def get_product_previews(self, asins: list[str]) -> dict[str, ProductPreview | None]: ...


class DigestPrices:
    """Amazon para un resumen: un producto sin datos no para a los demás. Un lote entero
    sin datos se pregunta uno a uno; si aún no ha dado ninguno, el fallo es de Amazon."""

    def __init__(self, source: PriceSource) -> None:
        self._source, self._answered = source, False

    def get_product_previews(self, asins: list[str]) -> dict[str, ProductPreview | None]:
        found = self._ask(asins)
        if not found and len(asins) > 1:
            for asin in asins:
                found |= self._ask([asin])
            if not found and not self._answered:
                raise ProductDataMissingError("Amazon no da datos de ningún producto")
        self._answered = self._answered or bool(found)
        return found

    def _ask(self, asins: list[str]) -> dict[str, ProductPreview | None]:
        try:
            return self._source.get_product_previews(asins)
        except ProductDataMissingError:
            logger.info("Resumen semanal: Amazon no da datos de %s", ", ".join(asins))
            return {}


@dataclass(frozen=True)
class DigestDeal:
    """Lo que enseña el resumen de un chollo."""

    title: str
    slug: str
    current_price: Decimal
    previous_price: Decimal | None
    discount_percentage: int | None
    affiliate_url: str | None
    image_url: str | None
    price_reference_type: str | None
    store: Any


def _with_price(deal, price: Decimal, discount: int | None) -> DigestDeal:
    return DigestDeal(
        title=deal.title, slug=deal.slug, current_price=price, previous_price=deal.previous_price,
        discount_percentage=discount, affiliate_url=deal.affiliate_url, image_url=deal.image_url,
        price_reference_type=getattr(deal, "price_reference_type", None), store=getattr(deal, "store", None),
    )


def with_current_prices(deals: list, prices: PriceSource) -> list[DigestDeal]:
    """Los que siguen valiendo, con su precio de ahora. Fuera los agotados, los que ya no
    llegan al descuento mínimo y los de Amazon que no se pueden comprobar. Si Amazon no
    responde, lanza. Los de otras tiendas, con el precio de la ficha: no hay dónde mirarlo."""
    amazon = {id(deal): deal.external_id for deal in deals if is_amazon_url(deal.affiliate_url or "")}
    asins = sorted({asin for asin in amazon.values() if asin})
    products = prices.get_product_previews(asins) if asins else {}
    valid = []
    for deal in deals:
        price, discount = Decimal(str(deal.current_price)), deal.discount_percentage
        if id(deal) in amazon:
            product = products.get(amazon[id(deal)])
            if product is None or not product.in_stock or product.current_price is None:
                logger.info("Resumen semanal: %s no está disponible o no se puede comprobar", deal.slug)
                continue
            now = Decimal(str(product.current_price)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if now != price:
                price, discount = now, shown_discount(now, deal.previous_price)
        try:
            ensure_discount(price, deal.previous_price)
        except DiscountTooLow:
            logger.info("Resumen semanal: %s ya no llega al descuento mínimo", deal.slug)
            continue
        valid.append(_with_price(deal, price, discount))
    return valid
