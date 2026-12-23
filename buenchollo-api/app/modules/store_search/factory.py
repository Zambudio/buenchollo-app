"""Las tiendas del buscador. Una fuente nueva (otra red, un proveedor de precios) se añade aquí."""

from functools import lru_cache

from app.core import database
from app.core.config import get_settings
from app.modules.store_search.application.amazon_source import AmazonSource
from app.modules.store_search.domain.ports import StoreSource
from app.modules.store_search.infrastructure.amazon_client import AmazonSearchClient
from app.modules.store_search.infrastructure.awin_source import AwinCatalogSource


def _open_session():
    if database.AsyncSessionLocal is None:
        raise RuntimeError("DATABASE_URL no configurada")
    return database.AsyncSessionLocal()


@lru_cache
def amazon_source() -> AmazonSource:
    """Una por proceso: comparte el token y las búsquedas en curso."""
    settings = get_settings()
    return AmazonSource(AmazonSearchClient(settings), _open_session, settings.store_search_amazon_daily_limit)


@lru_cache
def other_sources() -> list[StoreSource]:
    """Una vez por proceso: cada tienda limita sus consultas simultáneas."""
    advertisers = [a.strip() for a in get_settings().store_search_awin_advertisers.split(",") if a.strip()]
    return [AwinCatalogSource(advertiser, _open_session) for advertiser in advertisers]
