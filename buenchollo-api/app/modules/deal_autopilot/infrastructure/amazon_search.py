"""Búsquedas y comprobaciones en Amazon del publicador automático.

La cuota no es solo de este módulo: aquí hay tope diario persistido, espera
entre llamadas y retirada inmediata ante un 429."""

import asyncio
import logging
from datetime import datetime, timezone

import requests

from app.modules.deal_autopilot.domain.links import affiliate_link
from app.modules.deal_autopilot.domain.rules import AMAZON_ES_MERCHANT_ID, Offer, Rules
from app.modules.deal_autopilot.domain.targets import Target
from app.modules.products.application.preview_product_from_url import (
    ProductProviderBusyError,
    ProductProviderUnavailableError,
)
from app.modules.products.infrastructure.amazon_client import (
    ITEMS_ENDPOINT,
    MAX_ITEMS_PER_REQUEST,
    RESOURCES,
    SEARCH_ENDPOINT,
    AmazonProductClient,
    _j,
)
from app.modules.products.infrastructure.amazon_pace import wait_for_amazon_turn

logger = logging.getLogger(__name__)

SECONDS_BETWEEN_CALLS = 1.5
_RESOURCES = [*RESOURCES, "offersV2.listings.condition", "parentASIN"]


class AmazonPausedError(ProductProviderUnavailableError):
    """No se llama a Amazon: tope diario alcanzado o en espera tras un 429."""


def parse_offer(item: dict, tag: str, client: AmazonProductClient, *, fulfilled_by_amazon: bool = False) -> Offer:
    asin = str(item["asin"])
    preview = client._map_item(item, asin)
    listings = [e for e in _j(item, "offersV2", "listings", default=[]) or [] if isinstance(e, dict)]
    listing = next((e for e in listings if e.get("isBuyBoxWinner")), listings[0] if listings else {})
    merchant = str(_j(listing, "merchantInfo", "name", default="") or "")
    amazon_discount = _j(listing, "price", "savings", "percentage")
    return Offer(
        asin=asin,
        raw_title=str(_j(item, "itemInfo", "title", "displayValue", default="") or ""),
        brand=preview.brand or "",
        parent_asin=str(item.get("parentASIN") or "") or None,
        price=preview.current_price,
        previous_price=preview.original_price,
        amazon_discount=float(amazon_discount) if amazon_discount is not None else None,
        basis_type=str(_j(listing, "price", "savingBasis", "savingBasisType", default="") or ""),
        image_url=preview.image_url or "",
        images=tuple(preview.images),
        features=tuple(preview.features),
        in_stock=preview.in_stock,
        condition=str(_j(listing, "condition", "value", default="") or ""),
        sold_by_amazon=(
            fulfilled_by_amazon
            or _j(listing, "merchantInfo", "id") == AMAZON_ES_MERCHANT_ID
            or "amazon" in merchant.lower()
        ),
        seller_id=preview.seller_id,
        shipping=preview.shipping_type,
        ends_at=_parse_end(_j(listing, "dealDetails", "endTime")),
        affiliate_url=affiliate_link(asin, tag, item.get("detailPageURL") or ""),
    )


def _parse_end(value) -> datetime | None:
    if not value:
        return None
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


class AutopilotAmazonClient(AmazonProductClient):
    """Llamadas sueltas (síncronas); quien las usa es `BudgetedAmazon`."""

    def search_offers(self, target: Target, page: int, rules: Rules) -> list[Offer]:
        payload = {
            "partnerTag": self.settings.amazon_affiliate_tag,
            "keywords": target.keywords,
            "searchIndex": target.index,
            "itemCount": 10,
            "itemPage": page,
            "minSavingPercent": max(1, int(min(rules.min_discount, rules.min_discount_expensive))),
            "minPrice": int(rules.min_price * 100),
            "condition": "New",
            "availability": "Available",
            "deliveryFlags": ["FulfilledByAmazon"],
            "languagesOfPreference": ["es_ES"],
            "resources": _RESOURCES,
        }
        items = _j(self._post(SEARCH_ENDPOINT, payload), "searchResult", "items", default=[]) or []
        # Lo gestionado por Amazon lo garantiza el filtro de la búsqueda; el ítem no lo dice.
        return [
            parse_offer(item, self.settings.amazon_affiliate_tag, self, fulfilled_by_amazon=True)
            for item in items if isinstance(item, dict) and item.get("asin")
        ]

    def fetch_offers(self, asins: list[str]) -> dict[str, Offer]:
        items = self._items(asins, _RESOURCES)
        # Aquí no hay filtro de «gestionado por Amazon»: quien llama compara el vendedor.
        return {item["asin"]: parse_offer(item, self.settings.amazon_affiliate_tag, self) for item in items}

    def fetch_parents(self, asins: list[str]) -> dict[str, str]:
        return {item["asin"]: str(item.get("parentASIN") or "") for item in self._items(asins, ["parentASIN"])}

    def _items(self, asins: list[str], resources: list[str]) -> list[dict]:
        payload = {
            "partnerTag": self.settings.amazon_affiliate_tag,
            "itemIds": asins[:MAX_ITEMS_PER_REQUEST],
            "resources": resources,
            "languagesOfPreference": ["es_ES"],
        }
        items = _j(self._post(ITEMS_ENDPOINT, payload), "itemsResult", "items", default=[]) or []
        return [item for item in items if isinstance(item, dict) and item.get("asin")]

    def _post(self, endpoint: str, payload: dict) -> dict:
        if not self.settings.amazon_client_id or not self.settings.amazon_client_secret:
            raise ProductProviderUnavailableError("Faltan credenciales de Amazon")
        headers = {
            "Authorization": f"Bearer {self._get_token()}",
            "x-marketplace": "www.amazon.es",
            "Content-Type": "application/json",
        }
        wait_for_amazon_turn(self.settings)
        try:
            resp = requests.post(endpoint, json=payload, headers=headers, timeout=20)
        except requests.RequestException as exc:
            raise ProductProviderBusyError(f"Error llamando a Amazon: {type(exc).__name__}") from exc
        if resp.status_code == 404:
            return {}  # búsqueda sin resultados
        if resp.status_code == 429:
            raise ProductProviderBusyError("Amazon rechazó la petición (429)", rate_limited=True)
        if resp.status_code >= 500:
            raise ProductProviderBusyError(f"Amazon devolvió un error interno ({resp.status_code})")
        if resp.status_code != 200:
            logger.error("Amazon rechazó la petición automática %s: %s", resp.status_code, resp.text[:300])
            raise ProductProviderUnavailableError(f"Amazon rechazó la petición ({resp.status_code})")
        return resp.json()


class BudgetedAmazon:
    """Cada llamada gasta del tope diario (en BD: un reinicio no lo pone a cero)."""

    def __init__(self, client, repo, settings, *, sleep=asyncio.sleep):
        self.client = client
        self.repo = repo
        self.settings = settings
        self._sleep = sleep
        self._called = False

    async def search(self, target: Target, page: int, rules: Rules, now: datetime) -> list[Offer]:
        limit = min(self.settings.autopilot_discovery_daily_limit, self.settings.autopilot_amazon_daily_limit)
        return await self._call(limit, now, self.client.search_offers, target, page, rules)

    async def offers(self, asins: list[str], now: datetime) -> dict[str, Offer]:
        return await self._call(self.settings.autopilot_amazon_daily_limit, now, self.client.fetch_offers, asins)

    async def parents(self, asins: list[str], now: datetime) -> dict[str, str]:
        return await self._call(self.settings.autopilot_amazon_daily_limit, now, self.client.fetch_parents, asins)

    async def _call(self, limit: int, now: datetime, fn, *args):
        if not await self.repo.take_amazon_call(limit, now):
            raise AmazonPausedError("Tope diario de Amazon alcanzado o en espera tras un 429")
        await self.repo.commit()
        if self._called:
            await self._sleep(SECONDS_BETWEEN_CALLS)
        self._called = True
        try:
            result = await asyncio.to_thread(fn, *args)
        except ProductProviderBusyError as exc:
            if exc.rate_limited:
                await self.repo.back_off_amazon(now)
                await self.repo.commit()
            raise
        await self.repo.amazon_answered()
        return result
