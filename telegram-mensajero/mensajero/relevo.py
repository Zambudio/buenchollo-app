"""El encargo de publicar un post: una vez como mucho, con ritmo y sin insistir.

Cada respuesta es un estado del registro. «rechazado» y «anulado» garantizan que no
se ha enviado ni se enviará. Un «dudoso» se resuelve releyendo el canal: si está, es
«enviado»; si no está, se publica una vez más y nunca otra."""

import asyncio
import base64
import contextlib
import json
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
from mensajero.registro import DOUBTFUL, LOST, PREPARING, REJECTED, SENT, Doubt, Entry, Ledger
from mensajero.session import close_client
from mensajero.terminal import UserError

logger = logging.getLogger("mensajero")

MIN_GAP_SECONDS = 15
MAX_PER_DAY = 100
LIMITED_PAUSE_SECONDS = 24 * 3600
CHECK_SECONDS = 600
RETRY_SECONDS = 60
# Lo que se deja a Telegram para terminar de publicar antes de dar por cierto que no está.
SETTLE_SECONDS = 20
CLOCK_MARGIN_SECONDS = 60
# Pasado este tiempo un chollo que no salió ya no se repite. La API no deja publicar otra
# vez el mismo mientras pueda repetirse (`RETRY_POSSIBLE` en relay_repository.py).
REPEAT_SECONDS = 5 * 60
GIVE_UP_SECONDS = 15 * 60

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

    def pack(self) -> bytes:
        """Lo necesario para repetirlo, también tras un reinicio."""
        photo = base64.b64encode(self.photo).decode() if self.photo else None
        return json.dumps({"text": self.text, "entities": self.entities, "photo": photo}).encode()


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
            created = self.ledger.accept(order.key, order.pack())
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
                await self._resolve_doubts(only=order.key)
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

    # ── Resolver dudas ────────────────────────────────────────────────────────

    async def _resolve_doubts(self, only: str | None = None) -> None:
        """Con el turno cogido. Lo que no se pueda mirar ahora queda para la siguiente vuelta."""
        for doubt in self.ledger.doubts():
            if only not in (None, doubt.key):
                continue
            try:
                await self._resolve(doubt)
            except Exception as exc:
                self._note(exc)
                if self._now() - doubt.created > GIVE_UP_SECONDS:
                    self.ledger.give_up(doubt.key)
            entry = self.ledger.get(doubt.key)
            logger.warning("Envío dudoso: %s", entry.state if entry.final else "sin resolver todavía")

    async def _resolve(self, doubt: Doubt) -> None:
        self._check_pause()
        await self._sleep(max(0.0, doubt.tried + SETTLE_SECONDS - self._now()))
        door = await self._ready()
        post = json.loads(doubt.post)

        message_id = await door.find(
            post["text"], doubt.created - CLOCK_MARGIN_SECONDS, self.ledger.message_ids()
        )
        if message_id is not None:
            self.ledger.settle(doubt.key, SENT, message_id=message_id)
            return
        if doubt.repeated:
            # No verlo no demuestra que no vaya a salir: se sigue mirando y, si no aparece, queda dudoso.
            if self._now() - doubt.created > REPEAT_SECONDS:
                self.ledger.give_up(doubt.key)
            return
        entities = to_entities(post["entities"])
        photo = await door.upload(base64.b64decode(post["photo"])) if post["photo"] else None
        if not self.ledger.repeat(doubt.key, created_after=self._now() - REPEAT_SECONDS):
            self.ledger.settle(doubt.key, LOST, reason="no está en el canal")
            return
        try:
            # El mismo `random_id`: Telegram no publica dos veces el mismo.
            message_id, _ = await door.publish(post["text"], entities, photo, doubt.random_id)
        except (Rejected, WaitRequired, AccountLimited) as exc:
            self.ledger.settle(doubt.key, LOST, reason=self._note(exc))
        except UnknownDelivery:
            await self._disconnect()
        else:
            self.ledger.settle(doubt.key, SENT, message_id=message_id)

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
            async with self._lock:
                with contextlib.suppress(Exception):
                    await self._resolve_doubts()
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
