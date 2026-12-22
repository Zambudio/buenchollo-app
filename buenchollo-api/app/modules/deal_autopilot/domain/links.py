"""Enlace de afiliado: siempre a amazon.es y siempre con nuestro tag."""

from urllib.parse import parse_qsl, urlencode, urlsplit

_HOSTS = {"www.amazon.es", "amazon.es"}


def affiliate_link(asin: str, tag: str, detail_url: str = "") -> str:
    """La URL que da Amazon con `tag` puesto por nosotros, aunque trajera otro.
    Si no es de amazon.es o no lleva el ASIN, se construye desde cero."""
    if not tag:
        raise ValueError("Falta el tag de afiliado")
    parts = urlsplit(detail_url or "")
    query: list[tuple[str, str]] = []
    if parts.scheme == "https" and parts.hostname in _HOSTS and asin in parts.path:
        query = [(k, v) for k, v in parse_qsl(parts.query) if k.lower() not in ("tag", "ascsubtag")]
    return f"https://www.amazon.es/dp/{asin}?{urlencode([*query, ('tag', tag)])}"
