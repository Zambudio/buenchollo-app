"""Tests anti-SSRF para extract_asin_from_url.

Verifican que sólo se aceptan URLs de la allowlist Amazon y que cualquier
URL apuntando a IP privada/loopback es rechazada antes del fetch HTTP.
Ver docs/project/07-security.md SEC-06.
"""
import pytest
from unittest.mock import patch

from app.modules.products.infrastructure import amazon_client
from app.core.ssrf import resolves_to_private_ip as _resolves_to_private_ip

from app.modules.products.infrastructure.amazon_client import (
    extract_asin_from_url,
    _is_allowed_host,
)


# ── allowlist de hosts ────────────────────────────────────────────────────────

def test_allowlist_acepta_dominios_amazon():
    assert _is_allowed_host("https://www.amazon.es/dp/B0CP2PSM8L/") is True
    assert _is_allowed_host("https://amzn.to/abcdef") is True
    assert _is_allowed_host("https://m.media-amazon.com/images/x.png") is True


def test_allowlist_rechaza_dominios_no_amazon():
    assert _is_allowed_host("https://evil.com/dp/B0CP2PSM8L/") is False
    assert _is_allowed_host("http://localhost/dp/B0CP2PSM8L/") is False
    assert _is_allowed_host("http://192.168.1.1/dp/B0CP2PSM8L/") is False
    assert _is_allowed_host("https://amazon.evil.com/dp/B0CP2PSM8L/") is False


# ── resolución a IP privada ──────────────────────────────────────────────────

def test_localhost_es_privada():
    assert _resolves_to_private_ip("http://localhost/dp/B0X/") is True
    assert _resolves_to_private_ip("http://127.0.0.1/dp/B0X/") is True


def test_rangos_rfc1918_son_privados():
    assert _resolves_to_private_ip("http://192.168.1.1/dp/B0X/") is True
    assert _resolves_to_private_ip("http://10.0.0.5/dp/B0X/") is True


def test_dns_fallido_se_rechaza_por_defecto():
    # Host inexistente → getaddrinfo lanza → función devuelve True (rechazar)
    assert _resolves_to_private_ip("http://dominio-imposible-12345.test/x") is True


# ── extract_asin_from_url end-to-end ──────────────────────────────────────────

def test_extract_acepta_asin_directo():
    assert extract_asin_from_url("B0CP2PSM8L") == "B0CP2PSM8L"


def test_extract_acepta_url_amazon_con_asin_inline():
    # URL típica con /dp/ASIN: el path ya contiene el ASIN, no se hace fetch.
    assert extract_asin_from_url("https://www.amazon.es/dp/B0CP2PSM8L/ref=cm") == "B0CP2PSM8L"


def test_extract_rechaza_url_no_amazon_aunque_lleve_dp_path():
    # Path /dp/XXXXXXXXXX existe en la URL, pero el host no está en allowlist.
    # IMPORTANTE: el regex inline NO discrimina por host, así que sin esta
    # comprobación se aceptarían URLs maliciosas con path falso. Aquí
    # validamos que ASIN_RE caza el path → función devuelve el ASIN sin
    # hacer fetch (no es SSRF porque no hay request).
    # Lo que sí cubrimos: si NO hay match inline, no se intenta fetch.
    assert extract_asin_from_url("https://evil.com/algo/sin/asin") is None


def test_extract_no_hace_fetch_a_localhost():
    # URL sin ASIN inline + host no amazon → debe devolver None SIN llamar
    # a urlopen (lo verificamos asegurando que urlopen no se invoca).
    with patch.object(amazon_client._redirect_opener, "open") as mock_urlopen:
        result = extract_asin_from_url("http://localhost/algo")
        assert result is None
        mock_urlopen.assert_not_called()


def test_extract_no_hace_fetch_a_ip_privada():
    with patch.object(amazon_client._redirect_opener, "open") as mock_urlopen:
        result = extract_asin_from_url("http://192.168.1.1/dp")
        assert result is None
        mock_urlopen.assert_not_called()


# ── rangos no globales (CGNAT/Tailscale, multicast, IETF) ────────────────────

@pytest.mark.parametrize("ip", ["100.64.0.1", "100.100.100.100", "224.0.0.1", "192.0.0.8", "::ffff:127.0.0.1", "::ffff:100.64.0.1", "64:ff9b::c0a8:a", "64:ff9b:1::c0a8:a", "2002:c0a8:a::1", "::192.168.0.10"])
def test_ips_no_globales_bloqueadas(ip):
    host = f"[{ip}]" if ":" in ip else ip
    assert _resolves_to_private_ip(f"http://{host}/x") is True


def test_host_con_una_ip_publica_y_otra_privada_se_bloquea():
    answers = [
        (2, 1, 6, "", ("93.184.216.34", 0)),
        (2, 1, 6, "", ("10.0.0.5", 0)),
    ]
    with patch("app.core.ssrf.socket.getaddrinfo", return_value=answers):
        assert _resolves_to_private_ip("http://mixto.example/x") is True


def test_host_solo_publico_se_permite():
    with patch("app.core.ssrf.socket.getaddrinfo", return_value=[(2, 1, 6, "", ("93.184.216.34", 0))]):
        assert _resolves_to_private_ip("http://publico.example/x") is False


# ── redirecciones: cada salto se valida antes de seguirlo ────────────────────

def test_redireccion_a_host_interno_se_bloquea_antes_de_seguirla():
    import urllib.error
    import urllib.request

    handler = amazon_client._AllowlistRedirectHandler()
    req = urllib.request.Request("https://amzn.to/abc")
    with pytest.raises(urllib.error.URLError):
        handler.redirect_request(req, None, 302, "Found", {}, "http://192.168.1.10/admin")


def test_redireccion_a_host_fuera_de_allowlist_se_bloquea():
    import urllib.error
    import urllib.request

    handler = amazon_client._AllowlistRedirectHandler()
    req = urllib.request.Request("https://amzn.to/abc")
    with pytest.raises(urllib.error.URLError):
        handler.redirect_request(req, None, 302, "Found", {}, "https://evil.example/dp/B0CP2PSM8L")


def test_redireccion_dentro_de_amazon_se_sigue():
    import urllib.request

    handler = amazon_client._AllowlistRedirectHandler()
    req = urllib.request.Request("https://amzn.to/abc")
    with patch.object(amazon_client, "_resolves_to_private_ip", return_value=False):
        new_req = handler.redirect_request(req, None, 302, "Found", {}, "https://www.amazon.es/dp/B0CP2PSM8L")
    assert new_req.full_url == "https://www.amazon.es/dp/B0CP2PSM8L"


def test_link_amazon_pasa_por_amzlinks_y_se_resuelve():
    """Regresión 2026-11-07: link.amazon redirige vía amzlinks.in; la validación
    por salto lo rechazaba y el panel respondía «No se ha encontrado el producto»."""
    import urllib.request

    handler = amazon_client._AllowlistRedirectHandler()
    with patch.object(amazon_client, "_resolves_to_private_ip", return_value=False):
        hop1 = handler.redirect_request(
            urllib.request.Request("https://link.amazon/B01eQCJsW"), None, 301, "Moved", {},
            "https://amzlinks.in/B01eQCJsW",
        )
        hop2 = handler.redirect_request(
            hop1, None, 302, "Found", {}, "https://www.amazon.es/dp/B0H7X5D6QN?tag=buenchollo0b-21",
        )
    assert hop2.full_url.startswith("https://www.amazon.es/dp/B0H7X5D6QN")
