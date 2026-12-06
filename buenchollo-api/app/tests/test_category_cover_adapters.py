"""Adaptadores de portadas: búsqueda en Amazon (SearchItems) y subida a Storage."""

from io import BytesIO
from unittest.mock import MagicMock

import pytest
from PIL import Image

from app.modules.categories.infrastructure import cover_store as cover_store_module
from app.modules.categories.infrastructure.cover_store import CategoryCoverStore
from app.modules.products.application.preview_product_from_url import ProductProviderUnavailableError
from app.modules.products.infrastructure import amazon_client as amazon_module
from app.modules.products.infrastructure.amazon_client import SEARCH_ENDPOINT, AmazonProductClient


def _client():
    settings = MagicMock(amazon_client_id="id", amazon_client_secret="secret", amazon_affiliate_tag="tag-21")
    client = AmazonProductClient(settings)
    client._get_token = lambda: "token"
    return client


def _response(status=200, payload=None):
    resp = MagicMock(status_code=status, text="err")
    resp.json.return_value = payload or {}
    return resp


def test_search_devuelve_la_primera_imagen_de_amazon(monkeypatch):
    calls = []

    def fake_post(url, json, headers, timeout):
        calls.append((url, json))
        return _response(payload={"searchResult": {"items": [
            {"asin": "A"},
            {"asin": "B", "images": {"primary": {"large": {"url": "https://evil.example/x.jpg"}}}},
            {"asin": "C", "images": {"primary": {"large": {"url": "https://m.media-amazon.com/images/I/c.jpg"}}}},
        ]}})

    monkeypatch.setattr(amazon_module.requests, "post", fake_post)
    assert _client().search_image_url("drones") == "https://m.media-amazon.com/images/I/c.jpg"
    url, body = calls[0]
    assert url == SEARCH_ENDPOINT
    assert body["keywords"] == "drones"
    assert body["partnerTag"] == "tag-21"


def test_search_sin_resultados(monkeypatch):
    monkeypatch.setattr(amazon_module.requests, "post", lambda *a, **k: _response(payload={}))
    assert _client().search_image_url("nada") is None


def test_search_error_de_amazon(monkeypatch):
    monkeypatch.setattr(amazon_module.requests, "post", lambda *a, **k: _response(status=429))
    with pytest.raises(ProductProviderUnavailableError):
        _client().search_image_url("x")


def test_search_sin_credenciales():
    settings = MagicMock(amazon_client_id="", amazon_client_secret="")
    with pytest.raises(ProductProviderUnavailableError):
        AmazonProductClient(settings).search_image_url("x")


def _png() -> bytes:
    buffer = BytesIO()
    Image.new("RGB", (40, 30), "red").save(buffer, "PNG")
    return buffer.getvalue()


class _Download:
    def __init__(self, data, status=200):
        self.status_code = status
        self._data = data

    def iter_content(self, size):
        yield self._data

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_store_descarga_convierte_y_sube(monkeypatch):
    monkeypatch.setattr(cover_store_module.requests, "get", lambda *a, **k: _Download(_png()))
    storage = MagicMock()
    store = CategoryCoverStore(lambda: storage, "https://proj.supabase.co/")
    url = store.store("drones", "https://m.media-amazon.com/images/I/x.jpg")

    assert url.startswith("https://proj.supabase.co/storage/v1/object/public/deal-images/categories/drones-")
    assert url.endswith(".webp")
    path, data, options = storage.storage.from_.return_value.upload.call_args.args
    assert path.startswith("categories/drones-")
    assert data[:4] == b"RIFF"
    assert options["content-type"] == "image/webp"


def test_store_rechaza_hosts_que_no_son_de_amazon(monkeypatch):
    get = MagicMock()
    monkeypatch.setattr(cover_store_module.requests, "get", get)
    store = CategoryCoverStore(MagicMock, "https://proj.supabase.co")
    assert store.store("x", "https://169.254.169.254/latest") is None
    assert store.store("x", "http://m.media-amazon.com/x.jpg") is None
    get.assert_not_called()


def test_store_ignora_imagenes_invalidas(monkeypatch):
    monkeypatch.setattr(cover_store_module.requests, "get", lambda *a, **k: _Download(b"no es imagen"))
    storage = MagicMock()
    assert CategoryCoverStore(lambda: storage, "https://p").store("x", "https://m.media-amazon.com/x.jpg") is None
    storage.storage.from_.assert_not_called()
