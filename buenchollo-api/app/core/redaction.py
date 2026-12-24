"""Quita secretos de un texto antes de que llegue al registro o a Sentry.

Librerías como `httpx`, `requests` o `urllib3` escriben la URL entera en sus
mensajes y excepciones, y algunas APIs llevan la clave en ella. Se redacta de dos
maneras:

- por valor: los secretos de `Settings`, reconocidos por el nombre del campo (uno
  nuevo queda cubierto sin tocar nada aquí), y la contraseña de `DATABASE_URL`;
- por forma: lo que no está en el `.env`, como un token renovado o una clave que
  devuelve una API dentro de una URL.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from typing import Any
from urllib.parse import quote, quote_plus

from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

from app.core.config import get_settings

MASK = "***"

_SECRET_FIELD_SUFFIXES = ("_token", "_key", "_secret", "_password", "_dsn")
# Un valor más corto puede ser una palabra corriente: se borraría de todo el registro.
_MIN_SECRET_LENGTH = 8

# Lo capturado en el grupo 1 se conserva; el resto se sustituye.
_PATTERNS = (
    re.compile(r"(/bot)\d+(?::|%3A)[\w-]+", re.I),
    re.compile(r"(apikey/)[^/?#\s\"']+", re.I),
    re.compile(r"(/publisher/\d+/)[^/?#\s\"']+", re.I),
    # `token=…`, `access_token=…`, `client_secret=…` y las mismas claves en un JSON.
    re.compile(r"((?:token|secret|api_?key|password)(?:=[\"']?|[\"']:\s*[\"']))[^&#\s\"']+", re.I),
    re.compile(r"(Bearer\s+)[\w.~+/=-]+", re.I),
    re.compile(r"(://[^/\s:@]*:)[^/\s]+(?=@)"),
    # Tokens de Instagram y Facebook sueltos.
    re.compile(r"(?<![A-Za-z0-9])()(?:IG[A-Z]{2}|EAA)[\w-]{20,}"),
    # OpenAI repite parte de la clave en el 401 («sk-proj-****abcd»).
    re.compile(r"\b()sk-[\w-]{0,40}\*[\w*-]*"),
)

_EMAIL_LOCAL_PART = re.compile(r"([\w.%+-])[\w.%+-]{0,63}@(?=[\w-])")


def _written_forms(secret: str) -> set[str]:
    """El valor tal cual y como queda dentro de una URL, un JSON o un `repr`."""
    return {
        secret,
        quote(secret),
        quote(secret, safe=""),
        quote_plus(secret),
        json.dumps(secret)[1:-1],
        json.dumps(secret, ensure_ascii=False)[1:-1],
        repr(secret)[1:-1],
    }


@lru_cache(maxsize=1)
def _secret_values() -> tuple[str, ...]:
    """Calculado una sola vez: se consulta en cada línea del registro."""
    settings = get_settings()
    secrets = [getattr(settings, name) for name in type(settings).model_fields if name.endswith(_SECRET_FIELD_SUFFIXES)]
    if settings.database_url:
        try:
            secrets.append(make_url(settings.database_url).password or "")
        except ArgumentError:
            pass
    forms: set[str] = set()
    for secret in secrets:
        if len(secret.strip()) >= _MIN_SECRET_LENGTH:
            forms |= _written_forms(secret.strip())
    # Primero los largos: uno puede contener a otro.
    return tuple(sorted(forms, key=len, reverse=True))


def redact(text: str) -> str:
    for secret in _secret_values():
        text = text.replace(secret, MASK)
    for pattern in _PATTERNS:
        text = pattern.sub(r"\1" + MASK, text)
    return text


def redact_data(value: Any) -> Any:
    """Copia de `value` con todos sus textos redactados, también los anidados."""
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, dict):
        return {key: redact_data(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact_data(item) for item in value]
    return value


def mask_emails(text: str) -> str:
    """Deja la primera letra y el dominio: «p***@example.com»."""
    return _EMAIL_LOCAL_PART.sub(r"\1***@", text)
