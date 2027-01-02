"""Llamadas a la API de OpenAI del publicador, con una sola regla para decidir
si la IA está caída (modelo retirado, clave, cuota, servicio) o si el problema
es de una petición concreta."""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable

import requests
from urllib3.exceptions import NewConnectionError

from app.modules.blog_autopublish.domain.ports import AIUnavailableError

logger = logging.getLogger(__name__)

CHAT_URL = "https://api.openai.com/v1/chat/completions"
# Un 429, un 5xx o un corte de red pueden ser pasajeros: se reintentan.
RETRY_DELAYS = (3, 10)
# Esperar no los arregla: hay que cambiar la clave, el saldo o el modelo.
_NO_RETRY_CODES = {"insufficient_quota", "billing_hard_limit_reached"}


def _error(resp: requests.Response) -> tuple[str, str]:
    """(código, mensaje) del cuerpo de error de OpenAI."""
    try:
        error = resp.json().get("error") or {}
        return str(error.get("code") or ""), str(error.get("message") or "")
    except (ValueError, AttributeError):
        return "", ""


def _never_sent(exc: requests.RequestException) -> bool:
    cause = exc.args[0] if exc.args else None
    return isinstance(exc, requests.ConnectTimeout) or isinstance(getattr(cause, "reason", cause), NewConnectionError)


def post_openai(
    send: Callable[[], requests.Response], model: str, api_key: str, *, not_billed: Callable[[], None] | None = None
) -> requests.Response:
    """Respuesta correcta o un 400 (lo interpreta quien llama). Cualquier otro
    fallo, tras los reintentos que procedan, es `AIUnavailableError`.

    `not_billed` (imágenes, que cuestan): se llama por cada envío que consta que no se
    cobra. Si no consta (plazo agotado, corte a medias, error de la pasarela), no se
    reenvía: la imagen puede estar hecha y pagada."""
    for delay in (*RETRY_DELAYS, None):
        try:
            resp = send()
        except requests.RequestException as exc:
            reason, retry, clear = f"{type(exc).__name__}: {exc}", True, _never_sent(exc)
        else:
            if resp.ok or resp.status_code == 400:
                return resp
            code, _ = _error(resp)
            reason = describe(resp)
            retry = resp.status_code >= 500 or (resp.status_code == 429 and code not in _NO_RETRY_CODES)
            clear = resp.status_code < 500 or (resp.status_code in (500, 503) and any(_error(resp)))
        if not_billed:
            if clear:
                not_billed()
            else:
                retry = False
        if not retry or delay is None:
            raise unavailable(model, reason, api_key) from None
        time.sleep(delay)
    raise AssertionError("inalcanzable")


def describe(resp: requests.Response) -> str:
    code, message = _error(resp)
    if resp.status_code == 401:
        message = "clave rechazada"  # el texto de OpenAI repite parte de la clave
    return " ".join(part for part in (f"HTTP {resp.status_code}", code, message) if part)


def unavailable(model: str, reason: str, api_key: str) -> AIUnavailableError:
    """Motivo recortado y sin la clave, apto para el log y el aviso."""
    text = reason.replace(api_key, "***") if api_key else reason
    text = f"{model}: {text[:240]}"
    logger.warning("OpenAI no disponible para el publicador del blog: %s", text)
    return AIUnavailableError(text)


def error_code(resp: requests.Response) -> str:
    return _error(resp)[0]


class OpenAIChat:
    """Preguntas que se responden en JSON."""

    def __init__(self, api_key: str, timeout: float) -> None:
        self._api_key = api_key
        self._timeout = timeout

    def ask(self, model: str, content: list[dict] | str, effort: str = "low") -> dict | None:
        """La respuesta, o `None` si no sirve (JSON ilegible o petición que
        OpenAI rechaza solo por su contenido)."""
        resp = self._post(model, content, effort)
        if not resp.ok:
            # ¿Rechaza este texto o cualquier petición a este modelo?
            if not self._post(model, 'Responde solo JSON: {"ok": true}', effort).ok:
                raise unavailable(model, describe(resp), self._api_key)
            logger.warning("OpenAI rechazó una petición del publicador del blog: HTTP 400 %s", error_code(resp))
            return None
        try:
            answer = json.loads(resp.json()["choices"][0]["message"]["content"])
        except (ValueError, KeyError, IndexError, TypeError):
            logger.warning("Respuesta ilegible de la IA (%s) en el publicador del blog", model)
            return None
        return answer if isinstance(answer, dict) else None

    def _post(self, model: str, content: list[dict] | str, effort: str) -> requests.Response:
        return post_openai(
            lambda: requests.post(
                CHAT_URL,
                headers={"Authorization": f"Bearer {self._api_key}"},
                json={
                    "model": model,
                    "reasoning_effort": effort,
                    "response_format": {"type": "json_object"},
                    "messages": [{"role": "user", "content": content}],
                },
                timeout=self._timeout,
            ),
            model,
            self._api_key,
        )
