"""Cliente del mensajero (`telegram-mensajero`, contenedor propio en la red interna).

Publica en el canal principal con la cuenta del dueño, que conserva los iconos
animados. Aquí no se decide nada: una respuesta que no se entiende es None, y quien
llama la trata como «no se sabe»."""

import base64
from dataclasses import dataclass

import requests

SENT, REJECTED, DOUBTFUL, CANCELLED = "enviado", "rechazado", "dudoso", "anulado"
# Se envió con duda y se ha visto que no está en el canal ni va a salir.
LOST = "perdido"

HEALTH_TIMEOUT = (2, 5)
SEND_TIMEOUT = (3, 60)
CANCEL_TIMEOUT = (2, 4)


@dataclass(frozen=True)
class RelayHealth:
    ready: bool
    base: str
    reason: str | None = None
    session_lost: bool = False
    owner_id: int | None = None


@dataclass(frozen=True)
class RelayAnswer:
    state: str
    base: str
    message_id: int | None = None
    reason: str | None = None
    # False: el mensajero aún está comprobando si salió.
    final: bool = True


class RelayClient:
    def __init__(self, base_url: str, token: str, *, http=requests) -> None:
        self._base_url = base_url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {token}"}
        self._http = http

    def _ask(self, method: str, path: str, timeout: tuple[float, float], body: dict | None = None) -> dict | None:
        try:
            response = self._http.request(
                method, f"{self._base_url}{path}", json=body, headers=self._headers, timeout=timeout,
                allow_redirects=False,
            )
            data = response.json() if response.status_code == 200 else None
        except (requests.RequestException, ValueError):
            return None
        return data if isinstance(data, dict) else None

    def health(self) -> RelayHealth | None:
        data = self._ask("GET", "/health", HEALTH_TIMEOUT)
        if data is None or not data.get("base"):
            return None
        return RelayHealth(
            ready=data.get("lista") is True, base=str(data["base"]), reason=data.get("motivo"),
            session_lost=data.get("avisar") is True, owner_id=data.get("titular"),
        )

    def send(
        self, key: str, *, channel: str, text: str, entities: list[dict], photo: bytes | None, expires: float,
    ) -> RelayAnswer | None:
        return self._answer(self._ask("POST", "/relays", SEND_TIMEOUT, {
            "clave": key, "canal": channel, "texto": text, "entidades": entities,
            "foto": base64.b64encode(photo).decode("ascii") if photo else None, "caduca": expires,
        }))

    def cancel(self, key: str) -> RelayAnswer | None:
        return self._answer(self._ask("POST", f"/relays/{key}/cancel", CANCEL_TIMEOUT))

    def status(self, key: str) -> RelayAnswer | None:
        return self._answer(self._ask("GET", f"/relays/{key}", CANCEL_TIMEOUT))

    def session_notified(self) -> None:
        self._ask("POST", "/session/notified", CANCEL_TIMEOUT)

    @staticmethod
    def _answer(data: dict | None) -> RelayAnswer | None:
        if data is None or not data.get("estado") or not data.get("base"):
            return None
        return RelayAnswer(
            str(data["estado"]), str(data["base"]), data.get("message_id"), data.get("motivo"),
            final=data.get("final") is not False,
        )
