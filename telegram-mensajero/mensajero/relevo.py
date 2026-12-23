"""El encargo de publicar un post: una vez como mucho, con ritmo y sin insistir.

Cada respuesta es un estado del registro. «rechazado» y «anulado» garantizan que no
se ha enviado ni se enviará. Un «dudoso» nunca se vuelve a enviar: se busca en el canal
cuando la API pregunta y, si está, es «enviado»."""

import asyncio
import contextlib
import logging
import sqlite3
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from telethon import errors

from mensajero import network
from mensajero.canal import MainChannel, NotReady, new_random_id, to_entities
from mensajero.gateway import AccountLimited, Forbidden, Rejected, SessionLost, UnknownDelivery, WaitRequired
from mensajero.network import limited
from mensajero.registro import DOUBTFUL, PREPARING, REJECTED, SENT, Entry, Ledger
from mensajero.session import close_client
from mensajero.terminal import UserError

logger = logging.getLogger("mensajero")

MIN_GAP_SECONDS = 15
MAX_PER_DAY = 100
LIMITED_PAUSE_SECONDS = 24 * 3600
CHECK_SECONDS = 600
RETRY_SECONDS = 60
# Lo que se deja a Telegram para terminar de publicar antes de buscarlo en el canal.
SETTLE_SECONDS = 20
CLOCK_MARGIN_SECONDS = 60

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
        # Antes de esperar turno: así un reinicio sabe que no llegó a enviarse.
        try:
            created = self.ledger.accept(order.key, order.text)
        except sqlite3.Error:
            # Sin apuntarlo no se envía: es un no seguro. Hasta que se pueda, publica el bot.
            self.problem = "no se puede escribir el registro"
            logger.error("No se puede escribir el registro de envíos")
            return self.ledger.get(order.key) or Entry(REJECTED, reason=self.problem)
        async with self._lock:
            if created and self.ledger.get(order.key).state == PREPARING:
                try:
                    await self._deliver(order)
                except Exception as exc:
                    # Solo cuenta uno de los dos: rechazado si no se había reservado; si no, dudoso.
                    reason = self._note(exc)
                    self.ledger.reject(order.key, reason)
                    self.ledger.finish(order.key, DOUBTFUL, reason=reason)
                await self._look_for(order.key)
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
        if not self.ledger.reserve(order.key, order.expires):
            return
        try:
            message_id, icons_kept = await door.publish(order.text, entities, photo, new_random_id())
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

    # ── Dudas ─────────────────────────────────────────────────────────────────

    async def status(self, key: str) -> Entry | None:
        """Cómo quedó. Uno dudoso se vuelve a buscar en el canal."""
        if self.ledger.doubt(key):
            async with self._lock:
                await self._look_for(key)
        return self.ledger.get(key)

    async def _look_for(self, key: str) -> None:
        """Con el turno cogido. Solo lee: lo que no se vea sigue siendo dudoso."""
        doubt = self.ledger.doubt(key)
        if doubt is None:
            return
        try:
            self._check_pause()
            await self._sleep(max(0.0, doubt.tried + SETTLE_SECONDS - self._now()))
            door = await self._ready()
            message_id = await door.find(doubt.text, doubt.created - CLOCK_MARGIN_SECONDS, self.ledger.message_ids())
        except Exception as exc:
            self._note(exc)
            return
        if message_id is not None:
            self.ledger.found(key, message_id)

    def cancel(self, key: str) -> Entry:
        """Sin esperar turno: si se está preparando, gana quien antes llegue al registro."""
        return self.ledger.cancel(key)

    def _check_pause(self) -> None:
        if self._now() < float(self.ledger.setting(PAUSE) or 0):
            raise NotReady("en pausa por orden de Telegram")

    def _check_limits(self) -> None:
        self._check_pause()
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
