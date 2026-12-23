"""Firma de los enlaces que genera el servidor: solo se cuentan clics en ellos."""

import hashlib
import hmac
from datetime import date, timedelta


def sign(secret: str, store: str, url: str, day: date) -> str:
    message = f"store-click|{day.isoformat()}|{store}|{url}"
    return hmac.new(secret.encode(), message.encode(), hashlib.sha256).hexdigest()


def verify(secret: str, store: str, url: str, token: str, today: date) -> bool:
    """Vale el día en que se generó y el siguiente (una pestaña abierta de noche)."""
    return any(
        hmac.compare_digest(sign(secret, store, url, day).encode(), token.encode())
        for day in (today, today - timedelta(days=1))
    )
