"""El encargo de publicar un post: una vez como mucho, con ritmo y sin insistir.

Cada respuesta es un estado del registro. «rechazado» y «anulado» garantizan que no
se ha enviado ni se enviará; ante cualquier duda, «dudoso»."""

import asyncio
import contextlib
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from telethon import errors

from mensajero import network
from mensajero.canal import MainChannel, NotReady, new_random_id, to_entities
from mensajero.gateway import AccountLimited, Forbidden, Rejected, SessionLost, UnknownDelivery, WaitRequired
from mensajero.network import limited
from mensajero.registro import DOUBTFUL, REJECTED, SENT, Entry, Ledger
from mensajero.session import close_client
from mensajero.terminal import UserError

logger = logging.getLogger("mensajero")

MIN_GAP_SECONDS = 15
MAX_PER_DAY = 100
LIMITED_PAUSE_SECONDS = 24 * 3600
CHECK_SECONDS = 600
RETRY_SECONDS = 60

PAUSE, OWNER, DOWN = "pausa_hasta", "titular", "sesion_caida"
PENDING, NOTIFIED = "sin_avisar", "avisada"


@dataclass(frozen=True)
class Order:
    key: str
    channel: str
    text: str
    entities: list[dict]
    photo: bytes | None
    expires: float


class Relay:
    def __init__(
        self, ledger: Ledger, make_client: Callable[[], Any | None], *, now: Callable[[], float] = time.time,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.ledger = ledger
        self._make_client = make_client
        self._now, self._sleep = now, sleep
        self._client: Any | None = None
        self._door: MainChannel | None = None
        # Una sola cosa a la vez con la cuenta.
        self._lock = asyncio.Lock()
        self.problem: str | None = "arrancando"

    # ── Publicar ──────────────────────────────────────────────────────────────

    async def send(self, order: Order) -> Entry:
        async with self._lock:
            known = self.ledger.get(order.key)
            if known:
                return known
            try:
                await self._deliver(order)
            except Exception as exc:
                # Si ya estaba reservado, `reject` no cambia nada y sigue contando como enviado.
                reason = self._note(exc)
                self.ledger.reject(order.key, reason)
                self.ledger.finish(order.key, DOUBTFUL, reason=reason)
            entry = self.ledger.get(order.key)
            logger.info("Encargo %s (%s)", entry.state, entry.reason or "sin incidencias")
            return entry

    async def _deliver(self, order: Order) -> None:
        self._check_limits()
        door = await self._ready()
        if not door.is_same(order.channel):
            raise NotReady("la API pide otro canal")
        entities = to_entities(order.entities)
        photo = await door.upload(order.photo) if order.photo else None
        await self._sleep(max(0.0, self.ledger.last_sent() + MIN_GAP_SECONDS - self._now()))
        random_id = new_random_id()
        if not self.ledger.reserve(order.key, random_id, order.expires):
            return
        try:
            message_id, icons_kept = await door.publish(order.text, entities, photo, random_id)
        except (Rejected, WaitRequired, AccountLimited, Forbidden) as exc:
            # Dicho por Telegram, o no ha llegado a salir de aquí.
            self.ledger.finish(order.key, REJECTED, reason=self._note(exc))
        except UnknownDelivery as exc:
            self.ledger.finish(order.key, DOUBTFUL, reason=str(exc))
            await self._disconnect()
        except BaseException:
            self.ledger.finish(order.key, DOUBTFUL, reason="interrumpido")
            raise
        else:
            self.ledger.finish(order.key, SENT, message_id=message_id)
            if not icons_kept:
                logger.warning("El mensaje ha salido sin todos los iconos animados")

    def cancel(self, key: str) -> Entry:
        """Sin esperar turno: si se está preparando, gana quien antes llegue al registro."""
        return self.ledger.cancel(key)

    def _check_limits(self) -> None:
        if self._now() < float(self.ledger.setting(PAUSE) or 0):
            raise NotReady("en pausa por orden de Telegram")
        if self.ledger.sent_today() >= MAX_PER_DAY:
            raise NotReady("tope diario")

    # ── Conexión ──────────────────────────────────────────────────────────────

    async def _ready(self) -> MainChannel:
        """Conectado y con todo comprobado. Un segundo intento solo si la conexión ya estaba muerta."""
        reused = self._client is not None and self._client.is_connected()
        try:
            return await self._connect_and_check()
        except (UserError, ConnectionError):
            await self._disconnect()
            if not reused:
                raise
        return await self._connect_and_check()

    async def _connect_and_check(self) -> MainChannel:
        if self._client is None or not self._client.is_connected():
            await self._disconnect()
            self._client = self._make_client()
            if self._client is None:
                raise NotReady("sin sesión")
            await limited(self._client.connect(), network.CONNECT_SECONDS)
            self._door = MainChannel(self._client)
        await self._door.check()
        self._healthy()
        return self._door

    async def _disconnect(self) -> None:
        client, self._client, self._door = self._client, None, None
        if client is not None:
            await close_client(client)

    async def close(self) -> None:
        async with self._lock:
            await self._disconnect()

    # ── Estado ────────────────────────────────────────────────────────────────

    def _healthy(self) -> None:
        self.problem = None
        self.ledger.set(OWNER, self._door.owner_id)
        self.ledger.set(DOWN, None)

    def _note(self, exc: BaseException) -> str:
        """Apunta lo que implica el error y devuelve un motivo sin datos de la cuenta."""
        reason = str(exc) if isinstance(exc, (NotReady, Rejected, AccountLimited, UserError)) else type(exc).__name__
        if isinstance(exc, WaitRequired):
            reason = f"Telegram pide esperar {exc.seconds} s"
            self.ledger.set(PAUSE, self._now() + exc.seconds)
        elif isinstance(exc, (SessionLost, errors.AuthKeyNotFound, errors.UnauthorizedError, errors.AuthKeyError)):
            reason = "sesión cerrada"
            if self.ledger.setting(DOWN) is None:
                self.ledger.set(DOWN, PENDING)
        elif isinstance(exc, AccountLimited):
            self.ledger.set(PAUSE, self._now() + LIMITED_PAUSE_SECONDS)
        if not isinstance(exc, Rejected):
            self.problem = reason
        return reason

    async def check(self) -> None:
        async with self._lock:
            try:
                self._check_limits()
                await self._ready()
            except Exception as exc:
                before, reason = self.problem, self._note(exc)
                if reason != before:
                    logger.warning("El mensajero no está listo: %s", reason)

    async def watch(self) -> None:
        """Se entera de una sesión cerrada aunque no haya nada que publicar."""
        checked = 0.0
        while True:
            if self.problem or self._now() - checked >= CHECK_SECONDS:
                with contextlib.suppress(Exception):
                    await self.check()
                checked = self._now()
            await self._sleep(RETRY_SECONDS)

    def health(self) -> dict[str, Any]:
        problem = self.problem
        try:
            self._check_limits()
        except NotReady as exc:
            problem = str(exc)
        owner = self.ledger.setting(OWNER)
        return {
            "lista": problem is None, "motivo": problem, "avisar": self.ledger.setting(DOWN) == PENDING,
            "titular": int(owner) if owner else None,
        }

    def notified(self) -> None:
        if self.ledger.setting(DOWN) == PENDING:
            self.ledger.set(DOWN, NOTIFIED)
