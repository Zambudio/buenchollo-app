"""Búsqueda de productos en amazon.es con el cliente de Creators API del repo."""

from __future__ import annotations

import logging
import re
import time
from urllib.parse import urlparse

import requests

from app.core.config import Settings
from app.modules.blog_autopublish.domain.ports import AmazonCandidate, ProductFacts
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

    def search(self, keywords: str) -> list[AmazonCandidate]:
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
        headers = {
            "Authorization": f"Bearer {self._client._get_token()}",
            "x-marketplace": "www.amazon.es",
            "Content-Type": "application/json",
        }
        wait_for_amazon_turn(self._settings)
        resp = requests.post(SEARCH_ENDPOINT, json=payload, headers=headers, timeout=20)
        if resp.status_code != 200:
            logger.error("Amazon SearchItems error %s: %s", resp.status_code, resp.text[:300])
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

    def in_stock(self, asins: list[str]) -> dict[str, bool]:
        """ASIN con oferta disponible en amazon.es (GetItems en un solo lote)."""
        if not asins:
            return {}
        self._throttle()
        previews = self._client.get_product_previews(asins[:MAX_ITEMS_PER_REQUEST])
        return {
            asin: bool(preview and preview.in_stock and preview.current_price)
            for asin, preview in previews.items()
        }

    def facts(self, asins: list[str]) -> list[ProductFacts]:
        if not asins:
            return []
        self._throttle()
        previews = self._client.get_product_previews(asins[:MAX_ITEMS_PER_REQUEST])
        return [
            ProductFacts(
                asin=asin,
                title=preview.title,
                brand=preview.brand or "",
                features=tuple(preview.features or ()),
                image_url=preview.image_url or None,
                in_stock=bool(preview.in_stock and preview.current_price),
            )
            for asin in asins
            if (preview := previews.get(asin)) is not None
        ]

    def download_image(self, url: str) -> bytes | None:
        """Foto principal en su tamaño original (sin el sufijo `._SL500_`)."""
        if urlparse(url).hostname not in _IMAGE_HOSTS:
            return None
        for candidate in (_SIZE_SUFFIX.sub("", url), url):
            resp = requests.get(candidate, timeout=20, allow_redirects=False)
            if resp.status_code == 200 and 0 < len(resp.content) <= _MAX_IMAGE_BYTES:
                return resp.content
        return None

    def affiliate_url(self, asin: str) -> str:
        return f"https://www.amazon.es/dp/{asin}?tag={self._settings.amazon_affiliate_tag}"
