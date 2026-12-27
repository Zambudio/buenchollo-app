"""Búsqueda de productos en amazon.es con el cliente de Creators API del repo."""

from __future__ import annotations

import logging
import re
import time
from urllib.parse import urlparse

import requests

from app.core.config import Settings
from app.modules.blog_autopublish.domain.ports import AmazonCandidate, CatalogUnavailableError, ProductFacts
from app.modules.products.application.preview_product_from_url import ProductProviderUnavailableError
from app.modules.products.domain.entities import ProductPreview
from app.modules.products.infrastructure.amazon_client import (
    MAX_ITEMS_PER_REQUEST,
    SEARCH_ENDPOINT,
    AmazonProductClient,
    _j,
)
from app.modules.products.infrastructure.amazon_pace import wait_for_amazon_turn

logger = logging.getLogger(__name__)

_IMAGE_HOSTS = {"m.media-amazon.com", "images-eu.ssl-images-amazon.com", "images-na.ssl-images-amazon.com"}
_SIZE_SUFFIX = re.compile(r"\._[^/]*_(?=\.(?:jpg|jpeg|png|webp)$)", re.I)
_MAX_IMAGE_BYTES = 15 * 1024 * 1024
# Creators API admite ~1 petición por segundo por credencial.
_MIN_INTERVAL = 1.1
# Algo que siempre tiene resultados: si esto falla, no es por lo que se busca.
_CHECK_KEYWORDS = "auriculares"


def _is_outage(status: int) -> bool:
    return status in (401, 403, 429) or status >= 500


# Raíz de cada departamento del árbol de categorías; las promociones cuelgan de otra.
_CATEGORY_ROOT = "Categorías"


# Grupos de Amazon (en es_ES) que nunca son el aparato del artículo: «DWARF 3 GUÍA
# DE USUARIO» es un libro. «Texto digital» son los Kindle y «Videojuegos» trae
# también gafas y huertos: esos no se descartan.
_NOT_A_DEVICE = {
    "Libro", "Compra de libro digital", "Audible", "Música", "DVD", "Vídeo bajo demanda",
    "Software", "Software digital", "Tarjeta regalo",
}


def is_device(item: dict) -> bool:
    """Sin grupo no se sabe, y no se descarta."""
    return _j(item, "itemInfo", "classifications", "productGroup", "displayValue") not in _NOT_A_DEVICE


def category_ids(item: dict) -> frozenset[str]:
    """Categorías del producto, sin las promocionales («Top Brands…»)."""
    ids = set()
    for node in _j(item, "browseNodeInfo", "browseNodes", default=[]) or []:
        ancestors, parent = [], node.get("ancestor")
        while parent:
            ancestors.append(parent.get("displayName"))
            parent = parent.get("ancestor")
        if _CATEGORY_ROOT in ancestors and node.get("id"):
            ids.add(node["id"])
    return frozenset(ids)


class AmazonCatalog:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client = AmazonProductClient(settings)
        self._last_call = 0.0

    def _throttle(self) -> None:
        wait = _MIN_INTERVAL - (time.monotonic() - self._last_call)
        if wait > 0:
            time.sleep(wait)
        self._last_call = time.monotonic()

    def check(self) -> None:
        resp = self._search(_CHECK_KEYWORDS)
        if resp.status_code != 200:
            raise CatalogUnavailableError(f"búsqueda: HTTP {resp.status_code}")

    def _search(self, keywords: str) -> requests.Response:
        """La respuesta, si lo que dice es de esta búsqueda y no de todas."""
        self._throttle()
        payload = {
            "partnerTag": self._settings.amazon_affiliate_tag,
            "keywords": keywords,
            "searchIndex": "All",
            "itemCount": 10,
            "resources": [
                "images.primary.large",
                "itemInfo.title",
                "itemInfo.classifications",
                "browseNodeInfo.browseNodes",
                "browseNodeInfo.browseNodes.ancestor",
            ],
            "languagesOfPreference": ["es_ES"],
        }
        try:
            token = self._client._get_token()
        except (ProductProviderUnavailableError, requests.RequestException) as exc:
            raise CatalogUnavailableError(str(exc)[:200]) from exc
        headers = {
            "Authorization": f"Bearer {token}",
            "x-marketplace": "www.amazon.es",
            "Content-Type": "application/json",
        }
        wait_for_amazon_turn(self._settings)
        try:
            resp = requests.post(SEARCH_ENDPOINT, json=payload, headers=headers, timeout=20)
        except requests.RequestException as exc:
            raise CatalogUnavailableError(f"búsqueda: sin respuesta ({type(exc).__name__})") from exc
        if resp.status_code not in (200, 404):
            logger.error("Amazon SearchItems error %s: %s", resp.status_code, resp.text[:300])
        if _is_outage(resp.status_code):
            raise CatalogUnavailableError(f"búsqueda: HTTP {resp.status_code}")
        return resp

    def search(self, keywords: str) -> list[AmazonCandidate]:
        resp = self._search(keywords)
        if resp.status_code == 404:
            return []  # búsqueda sin resultados
        if resp.status_code != 200:
            resp.raise_for_status()
        items = _j(resp.json(), "searchResult", "items", default=[]) or []
        return [
            AmazonCandidate(
                asin=item["asin"],
                title=_j(item, "itemInfo", "title", "displayValue", default="") or "",
                image_url=_j(item, "images", "primary", "large", "url"),
                categories=category_ids(item),
            )
            for item in items
            if item.get("asin") and is_device(item)
        ]

    def _previews(self, asins: list[str]) -> dict[str, ProductPreview | None]:
        self._throttle()
        try:
            return self._client.get_product_previews(asins[:MAX_ITEMS_PER_REQUEST])
        except (ProductProviderUnavailableError, requests.RequestException) as exc:
            # Lo propio de un ASIN llega dentro de una respuesta correcta; esto es del servicio.
            raise CatalogUnavailableError(str(exc)[:200]) from exc

    def in_stock(self, asins: list[str]) -> dict[str, bool]:
        """ASIN con oferta disponible en amazon.es (GetItems en un solo lote)."""
        if not asins:
            return {}
        previews = self._previews(asins)
        return {
            asin: bool(preview and preview.in_stock and preview.current_price)
            for asin, preview in previews.items()
        }

    def facts(self, asins: list[str]) -> list[ProductFacts]:
        if not asins:
            return []
        previews = self._previews(asins)
        return [
            ProductFacts(
                asin=asin,
                title=preview.title,
                brand=preview.brand or "",
                features=tuple(preview.features or ()),
                image_url=preview.image_url or None,
                in_stock=bool(preview.in_stock and preview.current_price),
                model=preview.model or "",
            )
            for asin in asins
            if (preview := previews.get(asin)) is not None
        ]

    def download_image(self, url: str) -> bytes | None:
        """Foto principal en su tamaño original (sin el sufijo `._SL500_`)."""
        if urlparse(url).hostname not in _IMAGE_HOSTS:
            return None
        outage = None
        for candidate in (_SIZE_SUFFIX.sub("", url), url):
            try:
                resp = requests.get(candidate, timeout=20, allow_redirects=False)
            except requests.RequestException as exc:
                outage = f"sin respuesta ({type(exc).__name__})"
                continue
            if resp.status_code == 200 and 0 < len(resp.content) <= _MAX_IMAGE_BYTES:
                return resp.content
            outage = f"HTTP {resp.status_code}" if resp.status_code == 429 or resp.status_code >= 500 else None
        if outage:
            raise CatalogUnavailableError(f"foto: {outage}")
        return None

    def affiliate_url(self, asin: str) -> str:
        return f"https://www.amazon.es/dp/{asin}?tag={self._settings.amazon_affiliate_tag}"
