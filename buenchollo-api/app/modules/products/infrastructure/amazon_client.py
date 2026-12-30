"""Amazon Creators API adapter — HTTP directo con requests, sin SDK externo."""

import logging
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

import requests

from app.core.config import Settings
from app.core.ssrf import resolves_to_private_ip as _resolves_to_private_ip
from app.modules.products.application.preview_product_from_url import (
    ProductDataMissingError,
    ProductProviderBusyError,
    ProductProviderUnavailableError,
)
from app.modules.products.domain.entities import ProductPreview
from app.modules.products.infrastructure.amazon_pace import wait_for_amazon_turn

logger = logging.getLogger(__name__)

ASIN_RE = re.compile(r"/(?:dp|gp/product|product)/([A-Z0-9]{10})")
DIRECT_ASIN_RE = re.compile(r"^[A-Z0-9]{10}$")

# Allowlist de hosts contra los que aceptamos hacer follow del redirect
# al resolver una URL acortada. Defensa anti-SSRF (docs/project/07-security.md SEC-06):
# un admin malicioso o un token comprometido NO podrá usar este endpoint
# para escanear la LAN del NAS ni atacar servicios internos.
_ALLOWED_HOSTS = {
    "amazon.com", "www.amazon.com",
    "amazon.es", "www.amazon.es",
    "amazon.co.uk", "www.amazon.co.uk",
    "amazon.de", "www.amazon.de",
    "amazon.fr", "www.amazon.fr",
    "amazon.it", "www.amazon.it",
    "amazon.co.jp", "www.amazon.co.jp",
    "amazon.com.mx", "www.amazon.com.mx",
    "amzn.to", "amzn.eu", "a.co", "link.amazon",
    # Salto intermedio real de `link.amazon` (acortador de Amazon Associates):
    # link.amazon/<id> → amzlinks.in/<id> → www.amazon.es/dp/... Sin él, la
    # validación por salto rechazaba todos los enlaces de SiteStripe.
    "amzlinks.in",
    "m.media-amazon.com", "media-amazon.com",
}


def _is_allowed_host(url: str) -> bool:
    """True si el host de `url` está en la allowlist de Amazon."""
    try:
        parsed = urllib.parse.urlparse(url)
    except ValueError:
        return False
    host = (parsed.hostname or "").lower()
    return host in _ALLOWED_HOSTS


def is_amazon_url(url: str) -> bool:
    """De una tienda de Amazon o de uno de sus acortadores."""
    return _is_allowed_host(url)


RESOURCES = [
    "itemInfo.title",
    "itemInfo.byLineInfo",
    "itemInfo.features",
    "itemInfo.productInfo",
    "itemInfo.manufactureInfo",
    "itemInfo.technicalInfo",
    "itemInfo.classifications",
    "images.primary.large",
    "images.variants.large",
    "offersV2.listings.price",
    "offersV2.listings.availability",
    "offersV2.listings.dealDetails",
    "offersV2.listings.isBuyBoxWinner",
    "offersV2.listings.merchantInfo",
    "customerReviews.starRating",
    "customerReviews.count",
    "browseNodeInfo.browseNodes",
]

_AUTH_ENDPOINTS: dict[str, str] = {
    "2.1": "https://creatorsapi.auth.us-east-1.amazoncognito.com/oauth2/token",
    "2.2": "https://creatorsapi.auth.eu-south-2.amazoncognito.com/oauth2/token",
    "2.3": "https://creatorsapi.auth.us-west-2.amazoncognito.com/oauth2/token",
    "3.1": "https://api.amazon.com/auth/o2/token",
    "3.2": "https://api.amazon.co.uk/auth/o2/token",
    "3.3": "https://api.amazon.co.jp/auth/o2/token",
}

ITEMS_ENDPOINT = "https://creatorsapi.amazon/catalog/v1/getItems"
SEARCH_ENDPOINT = "https://creatorsapi.amazon/catalog/v1/searchItems"

# Límite documentado de GetItems en PA-API 5 (este Creators API lo hereda):
# máximo de ASIN por petición. El caller (p.ej. PriceCheckHandler) es quien
# trocea listas más largas en lotes de este tamaño.
MAX_ITEMS_PER_REQUEST = 10


# Códigos de error por ítem que significan "este producto no existe o no se
# puede consultar en amazon.es" (y no un fallo transitorio de la API).
_NOT_FOUND_CODES = {"InvalidParameterValue", "ItemNotAccessible"}
# Errores por producto que en realidad son de Amazon.
_OVERLOADED = re.compile("TooMany|Throttl|Internal|Unavailable")
_ASIN_TOKEN = r"(?<![A-Z0-9])(?:[0-9]{9}[0-9X]|[A-Z][A-Z0-9]{9})(?![A-Z0-9])"


def _not_found_asins(errors: list[dict]) -> set[str]:
    found: set[str] = set()
    for error in errors:
        if error.get("code") in _NOT_FOUND_CODES:
            found.update(re.findall(_ASIN_TOKEN, str(error.get("message") or "")))
    return found


def _j(obj: Any, *keys: str, default: Any = None) -> Any:
    """Recorre dicts anidados de forma segura."""
    for key in keys:
        if not isinstance(obj, dict):
            return default
        obj = obj.get(key)
        if obj is None:
            return default
    return obj if obj is not None else default


class _AllowlistRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Valida CADA salto de redirección antes de seguirlo.

    `urlopen` sigue redirecciones por su cuenta: sin esto, un acortador permitido
    podría redirigir a un host interno y la petición saldría antes de que se
    revalidara la URL final.
    """

    max_redirections = 5

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _is_safe_amazon_url(newurl):
            raise urllib.error.URLError("redirección a un host no permitido")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_redirect_opener = urllib.request.build_opener(_AllowlistRedirectHandler)


def _is_safe_amazon_url(url: str) -> bool:
    parsed = urllib.parse.urlparse(url)
    return (
        parsed.scheme in ("http", "https")
        and _is_allowed_host(url)
        and not _resolves_to_private_ip(url)
    )


def _resolve_final_url(url: str) -> str:
    """Sigue las redirecciones de un acortador de Amazon y devuelve la URL final."""
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with _redirect_opener.open(request, timeout=10) as response:
        return response.geturl()


def extract_asin_from_url(url_or_asin: str) -> str | None:
    """Extrae un ASIN de Amazon a partir de una URL o lo acepta directamente.

    Endurecido contra SSRF (docs/project/07-security.md SEC-06):
    1) Sólo aceptamos URLs cuyo host esté en `_ALLOWED_HOSTS` (Amazon
       multi-marketplace + acortadores oficiales).
    2) Antes del fetch, validamos que el host NO resuelve a una IP privada
       (defensa contra DNS rebinding y errores de allowlist).
    """
    value = url_or_asin.strip().upper()
    if DIRECT_ASIN_RE.match(value):
        return value

    match = ASIN_RE.search(url_or_asin)
    if match:
        return match.group(1)

    if not url_or_asin.lower().startswith("http"):
        return None

    if not _is_allowed_host(url_or_asin):
        logger.warning("URL rechazada por allowlist Amazon: host no permitido")
        return None

    if _resolves_to_private_ip(url_or_asin):
        logger.warning("URL rechazada: el host resuelve a una IP privada/loopback")
        return None

    try:
        final_url = _resolve_final_url(url_or_asin)
    except Exception:
        logger.info("No se pudo resolver redirección de URL Amazon.", exc_info=True)
        return None

    # Tras el redirect, el host final puede haber cambiado (amzn.to → amazon.es).
    # Re-validamos que sigue dentro de la allowlist.
    if not _is_allowed_host(final_url):
        logger.warning("Redirect llevó a host fuera de la allowlist Amazon")
        return None

    match = ASIN_RE.search(final_url)
    return match.group(1) if match else None


class AmazonProductClient:
    """Obtiene productos de Amazon Creators API mediante HTTP directo."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._token: str | None = None
        self._token_expires_at: float = 0.0

    def get_product_preview(self, url_or_asin: str) -> ProductPreview | None:
        if not self.settings.amazon_client_id or not self.settings.amazon_client_secret:
            raise ProductProviderUnavailableError("Faltan credenciales de Amazon en variables de entorno.")

        asin = extract_asin_from_url(url_or_asin)
        if not asin:
            return None

        token = self._get_token()
        item = self._fetch_item(asin, token)
        if not item:
            return None

        return self._map_item(item, asin)

    def get_product_previews(self, asins: list[str]) -> dict[str, ProductPreview | None]:
        """Versión en lote de `get_product_preview`: una única petición HTTP
        para varios ASIN en vez de una llamada por producto. El caller debe
        respetar `MAX_ITEMS_PER_REQUEST` — aquí no se trocea, para que un
        fallo de red en una llamada no oculte cuántos ASIN se pidieron a la
        vez ni fuerce reintentar lotes ya resueltos.

        Resultado: preview para los encontrados; `None` SOLO para los que
        Amazon declara inexistentes o inaccesibles en `errors`; los que faltan
        sin explicación se omiten (desconocidos). Una respuesta sin items ni
        errores por ítem se trata como fallo del lote: la revisión diaria
        terminaría ofertas por un problema de Amazon. Si no hay señal de que el
        problema sea suyo, el fallo es `ProductDataMissingError`."""
        if not self.settings.amazon_client_id or not self.settings.amazon_client_secret:
            raise ProductProviderUnavailableError("Faltan credenciales de Amazon en variables de entorno.")
        if not asins:
            return {}

        token = self._get_token()
        items, errors = self._fetch_response(asins, token)
        requested = set(asins)
        results: dict[str, ProductPreview | None] = {
            asin: None for asin in _not_found_asins(errors) if asin in requested
        }
        for item in items:
            item_asin = item.get("asin")
            if item_asin in requested:
                results[item_asin] = self._map_item(item, item_asin)
        if not results:
            overloaded = any(_OVERLOADED.search(str(error.get("code") or "")) for error in errors)
            raise (ProductProviderUnavailableError if overloaded else ProductDataMissingError)(
                "Amazon devolvió una respuesta sin productos ni errores por producto"
            )
        return results

    def search_image_url(self, keywords: str) -> str | None:
        """Imagen principal del primer resultado con foto de una búsqueda en
        amazon.es (SearchItems). Sirve para dar foto a una categoría que nunca
        ha tenido chollos; `None` si no hay resultados."""
        if not self.settings.amazon_client_id or not self.settings.amazon_client_secret:
            raise ProductProviderUnavailableError("Faltan credenciales de Amazon en variables de entorno.")
        payload = {
            "partnerTag": self.settings.amazon_affiliate_tag,
            "keywords": keywords,
            "searchIndex": "All",
            "itemCount": 5,
            "resources": ["images.primary.large", "itemInfo.title"],
            "languagesOfPreference": ["es_ES"],
        }
        headers = {
            "Authorization": f"Bearer {self._get_token()}",
            "x-marketplace": "www.amazon.es",
            "Content-Type": "application/json",
        }
        wait_for_amazon_turn(self.settings)
        try:
            resp = requests.post(SEARCH_ENDPOINT, json=payload, headers=headers, timeout=20)
        except requests.RequestException as exc:
            raise ProductProviderUnavailableError(f"Error llamando Amazon API: {exc}") from exc
        if resp.status_code != 200:
            logger.error("Amazon SearchItems error %s: %s", resp.status_code, resp.text[:300])
            raise ProductProviderUnavailableError(f"Amazon rechazó la búsqueda ({resp.status_code})")
        items = _j(resp.json(), "searchResult", "items", default=[]) or []
        for item in items:
            url = _j(item, "images", "primary", "large", "url")
            if url and _is_allowed_host(url):
                return url
        return None

    def _get_token(self) -> str:
        if self._token and time.time() < self._token_expires_at:
            return self._token

        version = self.settings.amazon_effective_credential_version
        auth_url = _AUTH_ENDPOINTS.get(version)
        if not auth_url:
            raise ProductProviderUnavailableError(f"Versión de credencial no soportada: {version}")

        is_lwa = version.startswith("3.")
        payload = {
            "grant_type": "client_credentials",
            "client_id": self.settings.amazon_client_id,
            "client_secret": self.settings.amazon_client_secret,
            "scope": "creatorsapi::default" if is_lwa else "creatorsapi/default",
        }

        try:
            resp = requests.post(
                auth_url,
                json=payload if is_lwa else None,
                data=None if is_lwa else payload,
                timeout=15,
            )
        except requests.RequestException as exc:
            raise ProductProviderBusyError(f"Error obteniendo token Amazon: {exc}") from exc

        if resp.status_code != 200:
            text = resp.text
            if "invalid_client" in text:
                raise ProductProviderUnavailableError(
                    "Amazon rechazó las credenciales (invalid_client). "
                    "Revisa AMAZON_CLIENT_ID y AMAZON_CLIENT_SECRET."
                )
            error = f"Error de autenticación Amazon ({resp.status_code}): {text[:200]}"
            if resp.status_code == 429 or resp.status_code >= 500:
                raise ProductProviderBusyError(error, rate_limited=resp.status_code == 429)
            raise ProductProviderUnavailableError(error)

        data = resp.json()
        self._token = data["access_token"]
        self._token_expires_at = time.time() + data.get("expires_in", 3600) - 30
        return self._token

    def _fetch_items(self, asins: list[str], token: str) -> list[dict]:
        return self._fetch_response(asins, token)[0]

    def _fetch_response(self, asins: list[str], token: str) -> tuple[list[dict], list[dict]]:
        """Una única petición HTTP con hasta `MAX_ITEMS_PER_REQUEST` ASIN.
        Devuelve (items, errores por ítem). Compartida por `_fetch_item`
        (lookup individual) y `get_product_previews` (lote)."""
        payload = {
            "partnerTag": self.settings.amazon_affiliate_tag,
            "itemIds": asins,
            "resources": RESOURCES,
            "languagesOfPreference": ["es_ES"],
        }
        headers = {
            "Authorization": f"Bearer {token}",
            "x-marketplace": "www.amazon.es",
            "Content-Type": "application/json",
        }

        wait_for_amazon_turn(self.settings)
        try:
            resp = requests.post(ITEMS_ENDPOINT, json=payload, headers=headers, timeout=20)
        except requests.RequestException as exc:
            raise ProductProviderBusyError(f"Error llamando Amazon API: {exc}") from exc

        if resp.status_code != 200:
            text = resp.text
            logger.error("Amazon API error %s: %s", resp.status_code, text[:500])
            if resp.status_code >= 500 or "InternalServerException" in text:
                raise ProductProviderBusyError(
                    "Amazon autenticó la petición pero devolvió error interno. Reintenta más tarde."
                )
            if resp.status_code == 429:
                raise ProductProviderBusyError("Amazon rechazó la petición (429)", rate_limited=True)
            raise ProductProviderUnavailableError(f"Amazon rechazó la petición ({resp.status_code})")

        data = resp.json()
        # Amazon responde 200 aunque algún ASIN falle: los que no existen en
        # amazon.es llegan como InvalidParameterValue en `errors`, sin item.
        errors = data.get("errors") or []
        for error in errors:
            logger.info(
                "Amazon no devolvió un item: %s %s", error.get("code"), error.get("message")
            )
        return _j(data, "itemsResult", "items", default=[]) or [], errors

    def _fetch_item(self, asin: str, token: str) -> dict | None:
        items = self._fetch_items([asin], token)
        if not items:
            logger.info("Amazon no encontró el ASIN %s", asin)
            return None
        return items[0]

    def _map_item(self, item: dict, asin: str) -> ProductPreview:
        product = ProductPreview(asin=item.get("asin") or asin)
        product.product_url = f"https://www.amazon.es/dp/{product.asin}"
        product.affiliate_url = (
            item.get("detailPageURL")
            or f"{product.product_url}?tag={self.settings.amazon_affiliate_tag}"
        )

        raw_title = _j(item, "itemInfo", "title", "displayValue", default="")
        product.title = self._clean_title(raw_title)
        product.brand = _j(item, "itemInfo", "byLineInfo", "brand", "displayValue", default="")
        product.model = _j(item, "itemInfo", "manufactureInfo", "model", "displayValue", default="") or ""
        product.category = self._extract_category(item)
        product.features = _j(item, "itemInfo", "features", "displayValues", default=[]) or []
        product.description = " ".join(product.features[:2]) if product.features else ""
        product.image_url = _j(item, "images", "primary", "large", "url", default="")

        variants = _j(item, "images", "variants", default=[]) or []
        variant_urls = [_j(v, "large", "url") for v in variants if isinstance(v, dict)]
        all_images = []
        if product.image_url:
            all_images.append(product.image_url)
        for url in variant_urls:
            if url and url not in all_images:
                all_images.append(url)
        product.images = all_images

        self._fill_price_data(product, item)
        self._fill_deal_data(product, item)
        self._fill_availability_data(product, item)
        return product

    @staticmethod
    def _fill_availability_data(product: ProductPreview, item: dict) -> None:
        listings = _j(item, "offersV2", "listings", default=[]) or []
        if not listings:
            product.in_stock = False
            return
        listing = next((entry for entry in listings if entry.get("isBuyBoxWinner")), listings[0])
        availability = listing.get("availability") or {}
        availability_type = str(availability.get("type") or "").upper()
        availability_message = str(availability.get("message") or "").lower()
        unavailable = availability_type in {"OUT_OF_STOCK", "UNAVAILABLE"} or any(
            phrase in availability_message
            for phrase in ("agotado", "no disponible", "out of stock", "unavailable")
        )
        product.in_stock = not unavailable

        product.seller_id = _j(listing, "merchantInfo", "id")
        delivery = listing.get("deliveryInfo") or {}
        if delivery.get("isAmazonFulfilled") is True:
            product.shipping_type = "Gestionado por Amazon"
        elif delivery.get("isAmazonFulfilled") is False:
            product.shipping_type = "Envio del vendedor"
        else:
            merchant = _j(listing, "merchantInfo", "name")
            product.shipping_type = str(merchant) if merchant else None

    @staticmethod
    def _fill_deal_data(product: ProductPreview, item: dict) -> None:
        listings = _j(item, "offersV2", "listings", default=[]) or []
        if not listings:
            return
        listing = next((e for e in listings if e.get("isBuyBoxWinner")), listings[0])
        deal_end = _j(listing, "dealDetails", "endTime")
        logger.debug("ASIN %s - deal_end raw: %s", product.asin, deal_end)
        if deal_end:
            date_part = str(deal_end).split("T")[0]
            product.expires_at = f"{date_part}T23:59:59"

    @staticmethod
    def _clean_title(raw_title: str) -> str:
        if not raw_title:
            return ""
        return re.split(r"(?:,\s+|\s+-\s+|\s+–\s+|\s+—\s+|\s+_\s+|\s+\|\s+|\|)", raw_title)[0].strip()

    @staticmethod
    def _extract_category(item: dict) -> str:
        nodes = _j(item, "browseNodeInfo", "browseNodes", default=[]) or []
        names = [n.get("displayName", "") for n in nodes if isinstance(n, dict)]
        return " > ".join([n for n in names if n][:3])

    @staticmethod
    def _fill_price_data(product: ProductPreview, item: dict) -> None:
        listings = _j(item, "offersV2", "listings", default=[]) or []
        if not listings:
            return
        listing = next((e for e in listings if e.get("isBuyBoxWinner")), listings[0])

        money = _j(listing, "price", "money")
        if isinstance(money, dict):
            product.current_price = money.get("amount")
            product.currency = money.get("currency", "EUR")

        original_money = _j(listing, "price", "savingBasis", "money")
        if isinstance(original_money, dict):
            product.original_price = original_money.get("amount")
            product.reference_basis = str(_j(listing, "price", "savingBasis", "savingBasisType", default="") or "")

        savings_pct = _j(listing, "price", "savings", "percentage")
        if savings_pct:
            product.discount_percentage = int(savings_pct)
        elif (
            product.current_price is not None
            and product.original_price is not None
            and product.original_price > product.current_price
        ):
            product.discount_percentage = round(
                ((product.original_price - product.current_price) / product.original_price) * 100
            )
