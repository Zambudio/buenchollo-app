"""Una búsqueda en amazon.es con el precio nuevo y el usado más bajos."""

import re
from decimal import Decimal

import requests

from app.core.text import normalize
from app.modules.blog_autopublish.infrastructure.amazon_catalog import is_device
from app.modules.deal_autopilot.domain.links import affiliate_link
from app.modules.products.application.preview_product_from_url import (
    ProductProviderBusyError,
    ProductProviderUnavailableError,
)
from app.modules.products.infrastructure.amazon_client import SEARCH_ENDPOINT, AmazonProductClient, _j
from app.modules.store_search.domain.matching import Article
from app.modules.store_search.domain.ports import StoreOffer

_TIMEOUT_SECONDS = 8
_IMAGE_PREFIX = "https://m.media-amazon.com/"
_NOT_AVAILABLE = {"OUT_OF_STOCK", "UNAVAILABLE"}
# Amazon da por nuevos muchos reacondicionados: solo lo dice el título.
_REFURBISHED = re.compile(r"\b(?:reacondicionad[oa]s?|renewed|refurbished)\b")
_RESOURCES = [
    "itemInfo.title",
    "itemInfo.byLineInfo",
    "itemInfo.classifications",
    "images.primary.medium",
    "offersV2.listings.price",
    "offersV2.listings.availability",
    "offersV2.listings.condition",
]


def _condition(listing: dict) -> str | None:
    value = _j(listing, "condition", "value")
    return "Used" if value == "New" and _j(listing, "condition", "subCondition") == "Refurbished" else value


def _lowest(item: dict, *conditions: str) -> Decimal | None:
    prices = [
        Decimal(str(amount))
        for listing in _j(item, "offersV2", "listings", default=[]) or []
        if _condition(listing) in conditions
        and _j(listing, "availability", "type") not in _NOT_AVAILABLE
        and _j(listing, "price", "money", "currency") == "EUR"
        and (amount := _j(listing, "price", "money", "amount"))
    ]
    return min(prices, default=None)


def parse_item(item: dict, tag: str) -> tuple[Article, StoreOffer] | None:
    asin, title = item.get("asin"), _j(item, "itemInfo", "title", "displayValue")
    refurbished = bool(title and _REFURBISHED.search(normalize(title)))
    if refurbished:
        new, used = _lowest(item, "New", "Used"), None
    else:
        new, used = _lowest(item, "New"), _lowest(item, "Used")
    if not asin or not title or not is_device(item) or (new is None and used is None):
        return None
    image = _j(item, "images", "primary", "medium", "url", default="")
    article = Article(title, _j(item, "itemInfo", "byLineInfo", "brand", "displayValue", default=""))
    return article, StoreOffer(
        title=title,
        url=affiliate_link(asin, tag, item.get("detailPageURL") or ""),
        price=new,
        used_price=used,
        in_stock=True,
        refurbished=refurbished,
        image_url=image if image.startswith(_IMAGE_PREFIX) else None,
    )


class AmazonSearchClient(AmazonProductClient):
    def search(self, query: str) -> list[tuple[Article, StoreOffer]]:
        if not self.settings.amazon_client_id or not self.settings.amazon_client_secret:
            raise ProductProviderUnavailableError("Faltan credenciales de Amazon")
        payload = {
            "partnerTag": self.settings.amazon_affiliate_tag,
            "keywords": query,
            "searchIndex": "All",
            "itemCount": 10,
            "resources": _RESOURCES,
            "languagesOfPreference": ["es_ES"],
        }
        headers = {
            "Authorization": f"Bearer {self._get_token()}",
            "x-marketplace": "www.amazon.es",
            "Content-Type": "application/json",
        }
        try:
            resp = requests.post(SEARCH_ENDPOINT, json=payload, headers=headers, timeout=_TIMEOUT_SECONDS)
        except requests.RequestException as exc:
            raise ProductProviderBusyError(f"Error llamando a Amazon: {type(exc).__name__}") from exc
        if resp.status_code == 404:
            return []  # búsqueda sin resultados
        if resp.status_code != 200:
            raise ProductProviderBusyError(
                f"Amazon rechazó la búsqueda ({resp.status_code})", rate_limited=resp.status_code == 429
            )
        items = _j(resp.json(), "searchResult", "items", default=[]) or []
        parsed = (parse_item(item, self.settings.amazon_affiliate_tag) for item in items if isinstance(item, dict))
        return [entry for entry in parsed if entry]
