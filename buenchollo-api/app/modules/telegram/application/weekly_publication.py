"""«Los chollos de la semana» en el canal principal, los domingos por la noche.

Sale por la misma vía que lo programado y lo automático (`main_channel.py`, ADR-031): el
mensajero, con el bot de respaldo, y un encargo en `telegram_relays` con una clave por
semana. Ese encargo es lo que impide repetirlo, también tras una caída.

La tarea da varios pasos hasta medianoche. Cada uno mira cómo quedó el anterior: si no
hay nada apuntado, lo publica; si es seguro que no salió, lo reintenta; si salió o está en
duda, no hace nada (las dudas las resuelve y avisa `doubts.py`). El lunes se avisa si no
consta ningún envío.

A mano solo se puede en domingo, con la misma clave; otro día la semana saldría dos veces.
Sus rechazos no gastan los intentos de la noche."""

import asyncio
import logging
from datetime import datetime, time, timedelta, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.core import events
from app.core.channels import channel_kind, whatsapp_publishes
from app.core.config import Settings
from app.core.jobs import job_session
from app.modules.deals.domain.week import MADRID, week_window
from app.modules.products.application.preview_product_from_url import ProductProviderUnavailableError
from app.modules.telegram.application.doubts import record_doubt
from app.modules.telegram.application.main_channel import MainChannelPublisher, build_main_channel_publisher
from app.modules.telegram.application.publications import record_safely
from app.modules.telegram.application.weekly_digest import (
    WeeklyDigest, WeeklyDigestService, build_weekly_digest_service, week_label,
)
from app.modules.telegram.application.whatsapp_copy import send_whatsapp_copy
from app.modules.telegram.domain.exceptions import TelegramPublicationConflict, WeeklyDigestOnlyOnSunday
from app.modules.telegram.domain.models import (
    RELAY_FAILED, RELAY_NOT_SENT, RELAY_SENT, WEEKLY_CONTENT, TelegramRelay,
)
from app.modules.telegram.infrastructure.publication_repository import TelegramPublicationRepository
from app.modules.telegram.infrastructure.relay_repository import TelegramRelayRepository
from app.modules.telegram.infrastructure.telegram_bot import TelegramBot

logger = logging.getLogger(__name__)

STARTS_AT = time(22, 30)
MAX_ATTEMPTS = 3
SOURCE = "weekly"
# Quién lo pidió, en el encargo.
AUTOMATIC, BY_HAND = "auto", "panel"
NOT_OUT = (RELAY_FAILED, RELAY_NOT_SENT)
# Lo que se deja a quien lo acaba de enviar para apuntarlo y pasarlo a WhatsApp.
FINISH_WITHIN = timedelta(minutes=5)


def is_due(now: datetime) -> bool:
    local = now.astimezone(MADRID)
    return local.weekday() == 6 and local.time() >= STARTS_AT


def _content(now: datetime) -> str:
    return f"{WEEKLY_CONTENT}{week_window(now).last_day.isoformat()}"


def _spent(attempts: list[TelegramRelay]) -> int:
    return sum(relay.source == AUTOMATIC and relay.state in NOT_OUT for relay in attempts)


class WeeklyPublisher:
    def __init__(
        self, session, settings: Settings, digests: WeeklyDigestService, main_channel: MainChannelPublisher,
        bot: TelegramBot, relays: TelegramRelayRepository, publications: TelegramPublicationRepository,
    ) -> None:
        self._session, self._settings, self._digests = session, settings, digests
        self._main_channel, self._bot = main_channel, bot
        self._relays, self._publications = relays, publications
        self._chat = settings.telegram_main_channel_id

    async def run_due(self, now: datetime) -> bool:
        """Un paso del domingo. True si lo ha publicado."""
        attempts = await self._relays.attempts(self._chat, _content(now))
        if await self._out_or_in_doubt(attempts) or _spent(attempts) >= MAX_ATTEMPTS:
            return False
        try:
            digest, sent = await self.publish(now)
        except TelegramPublicationConflict as exc:
            logger.info("Resumen semanal: no se publica en este paso (%s)", exc)
            return False
        except ProductProviderUnavailableError as exc:
            logger.warning("Resumen semanal: Amazon no deja comprobar los precios (%s); se reintenta", exc)
            return False
        if not sent and digest.deals and _spent(attempts) + 1 >= MAX_ATTEMPTS:
            await self._alert(
                f"⚠️ {digest.title}: no ha salido en el canal principal tras {MAX_ATTEMPTS} intentos. "
                "No se reintenta solo."
            )
        return sent

    async def check_last(self, now: datetime) -> None:
        """El lunes: que una semana sin publicar no pase en silencio."""
        sunday = now - timedelta(days=1)
        if await self._out_or_in_doubt(await self._relays.attempts(self._chat, _content(sunday))):
            return
        logger.error("Resumen semanal: el del domingo no ha salido")
        await self._alert(
            f"⚠️ Los chollos de la semana · {week_label(week_window(sunday))}: no ha salido en el canal principal. "
            "No se publica solo; el motivo está en el registro del scheduler."
        )

    async def publish_by_hand(self, now: datetime) -> tuple[WeeklyDigest, bool]:
        if now.astimezone(MADRID).weekday() != 6:
            raise WeeklyDigestOnlyOnSunday()
        return await self.publish(now, BY_HAND)

    async def publish(self, now: datetime, asked_by: str = AUTOMATIC) -> tuple[WeeklyDigest, bool]:
        """Lo publica una sola vez por semana. False: no había chollos o es seguro que no salió.
        Lanza si ya salió, se está enviando o quedó en duda."""
        digest = await self._digests.preview(now)
        if not digest.deals:
            logger.warning("Resumen semanal: ningún chollo de la semana; no se envía")
            return digest, False
        in_whatsapp = await self._already_in_whatsapp(now)
        image = await asyncio.to_thread(self._digests.collage, digest)
        await self._session.commit()  # sin transacción abierta mientras se envía
        relay = {
            "key": f"w-{digest.window.last_day.isoformat()}", "content": _content(now), "title": digest.title,
            "source": asked_by,
        }
        text = await self._main_channel.publish(
            self._bot, text=digest.telegram_text, entities_for=self._digests.entities_for(digest), image_url=None,
            chat_id=self._chat, card=image, data=None, use_relay=self._main_channel.handles(self._chat),
            # Como lo automático: ante la duda no se repite. Sin collage sale solo el texto.
            card_only=image is not None, **relay,
        )
        if text is None:
            if not self._bot.last_connection_reset:
                logger.error("Telegram rechazó el resumen semanal: %s", self._bot.last_error)
                return digest, False
            # Solo sin collage: pudo llegar, así que no se repite y se avisa.
            relay["key"] += "-corte"
            await record_doubt(
                self._session, self._bot, self._settings.telegram_admin_channel_id, channel_id=self._chat, **relay
            )
            await self._session.commit()
        logger.info("Resumen semanal publicado en el canal principal (%d chollos)", digest.count)
        message_id = self._bot.last_message_id  # la copia de WhatsApp lo pisa
        if not in_whatsapp:
            await self._to_whatsapp(digest, image)
        await self._record(digest.full_text, message_id)
        return digest, True

    async def _already_in_whatsapp(self, now: datetime) -> bool:
        """Una duda también va a WhatsApp, y lo registrado ya pasó por ahí. Si al final no
        salió en Telegram, el reintento no lo lleva otra vez."""
        not_out = [r for r in await self._relays.attempts(self._chat, _content(now)) if r.state == RELAY_NOT_SENT]
        return bool(not_out) and await self._publications.exists_since(self._chat, SOURCE, not_out[0].created_at)

    async def _to_whatsapp(self, digest: WeeklyDigest, image: bytes | None) -> None:
        """A la cola del Canal o, si el canal principal no cuenta para WhatsApp, copia al Admin."""
        if whatsapp_publishes(self._chat, self._settings):
            await events.publish(events.WhatsAppPostRequested(
                telegram_text=digest.full_text, whatsapp_text=digest.whatsapp_text, image=image,
            ))
            return
        await asyncio.to_thread(
            send_whatsapp_copy, self._bot, chat_id=self._settings.telegram_admin_channel_id,
            telegram_text=digest.full_text, whatsapp_text=digest.whatsapp_text, automatic=True,
        )

    async def _record(self, text: str, message_id: int | None = None) -> None:
        """Lo último de todo: si falta, el proceso cayó antes de terminar."""
        await record_safely(
            self._session, self._publications, None, text=text, channel_id=self._chat,
            kind=channel_kind(self._chat, self._settings), source=SOURCE, message_id=message_id,
        )
        await self._session.commit()

    async def _out_or_in_doubt(self, attempts: list[TelegramRelay]) -> bool:
        other = [relay for relay in attempts if relay.state not in NOT_OUT]
        for relay in other:
            if relay.state == RELAY_SENT and relay.closed_at <= datetime.now(timezone.utc) - FINISH_WITHIN:
                await self._report_unfinished(relay)
        return bool(other)

    async def _report_unfinished(self, relay: TelegramRelay) -> None:
        if await self._publications.exists_since(self._chat, SOURCE, relay.created_at):
            return
        if not await self._relays.claim_notice(relay.key):
            return  # ya se avisó, aunque no se pudiera registrar
        logger.error("Resumen semanal: salió en Telegram, pero el proceso no terminó")
        await self._record("Los chollos de la semana (sin el texto: el proceso cayó al enviarlo)", relay.message_id)
        await self._alert(
            "⚠️ Los chollos de la semana ha salido en Telegram, pero el proceso se cortó y puede faltar en WhatsApp. "
            "No lo repitas en Telegram."
        )

    @staticmethod
    async def _alert(text: str) -> None:
        await events.publish(events.AdminAlert(text))


def build_weekly_publisher(session: AsyncSession, settings: Settings) -> WeeklyPublisher:
    return WeeklyPublisher(
        session, settings, build_weekly_digest_service(session, settings),
        build_main_channel_publisher(session, settings), TelegramBot(settings.telegram_bot_token),
        TelegramRelayRepository(lambda: AsyncSession(bind=session.bind, expire_on_commit=False)),
        TelegramPublicationRepository(session),
    )


def _enabled(settings: Settings) -> bool:
    if not settings.weekly_digest_enabled:
        logger.info("Resumen semanal desactivado (WEEKLY_DIGEST_ENABLED=false)")
        return False
    if not settings.telegram_main_channel_id or not settings.telegram_bot_token or not settings.database_url:
        logger.warning("Resumen semanal sin canal principal, token de Telegram o base de datos: no se envía")
        return False
    return True


async def _run(settings: Settings, now: datetime) -> bool:
    if not _enabled(settings):
        return False
    async with job_session(settings) as session:
        return await build_weekly_publisher(session, settings).run_due(now)


async def _check(settings: Settings, now: datetime) -> None:
    if _enabled(settings):
        async with job_session(settings) as session:
            await build_weekly_publisher(session, settings).check_last(now)


def run_weekly_deals_digest(settings: Settings) -> bool:
    """Job de APScheduler (síncrono): cada paso del domingo por la noche."""
    now = datetime.now(timezone.utc)
    return is_due(now) and asyncio.run(_run(settings, now))


def run_weekly_digest_check(settings: Settings) -> None:
    """Job de APScheduler (síncrono): el lunes por la mañana."""
    asyncio.run(_check(settings, datetime.now(timezone.utc)))
