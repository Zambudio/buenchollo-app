"""Publicar en el canal principal: con el mensajero, que conserva los iconos
animados, o con el bot. Nunca con los dos (ADR-031).

La regla: el bot solo publica si nunca se llamó al mensajero o si este ha confirmado
que no lo ha enviado ni lo enviará. Lo dudoso no lo repite nadie: el mensajero
lo busca en el canal (`doubts.py`)."""

import asyncio
import contextlib
import hashlib
import io
import logging
import re
import time
from collections.abc import Awaitable, Callable
from datetime import datetime

from PIL import Image
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.channels import channel_kind
from app.core.config import Settings
from app.modules.affiliates.domain.links import canonicalize
from app.modules.telegram.application.deal_photo import caption_for, send_deal_post
from app.modules.telegram.application.delivery import in_doubt
from app.modules.telegram.domain.models import (
    RELAY_BOT, RELAY_CALLING, RELAY_DOUBTFUL, RELAY_FAILED, RELAY_SENT, RELAY_UNKNOWN,
)
from app.modules.telegram.infrastructure.relay_client import (
    CANCELLED, DOUBTFUL, REJECTED, SENT, RelayAnswer, RelayClient,
)
from app.modules.telegram.infrastructure.relay_repository import TelegramRelayRepository

logger = logging.getLogger(__name__)

# Pasado este tiempo sin empezar a enviarlo, el mensajero lo rechaza.
EXPIRES_SECONDS = 25
CANCEL_SECONDS = 10
CANCEL_EVERY_SECONDS = 1
# El mismo tope que el mensajero (canal.py).
MAX_PHOTO_BYTES = 5 * 1024 * 1024
_URL = re.compile(r"https?://\S+")


def content_of(deal_id: object | None, text: str, asin: str | None = None) -> str:
    """Qué se publica, para no sacar lo mismo dos veces con claves distintas. En Amazon, el
    producto: una automática todavía no tiene ficha cuando se envía, y un enlace corto
    (`link.amazon`) no dice cuál es, así que manda el `asin` de la ficha."""
    known = [f"https://www.amazon.es/dp/{asin}"] if asin else []
    for url in [*known, *_URL.findall(text)]:
        with contextlib.suppress(ValueError):
            link = canonicalize(url)
            if link.asin:
                return link.canonical_url
    return str(deal_id) if deal_id else "texto:" + hashlib.sha256(text.strip().encode()).hexdigest()


def _telegram_photo(image: bytes) -> bytes | None:
    """JPEG o PNG, que es lo que admite el mensajero; None si no se puede leer."""
    if image.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n")):
        return image if len(image) <= MAX_PHOTO_BYTES else None
    try:
        with Image.open(io.BytesIO(image)) as picture:
            rgba = picture.convert("RGBA")
        flat = Image.new("RGB", rgba.size, "white")
        flat.paste(rgba, mask=rgba.getchannel("A"))
        out = io.BytesIO()
        flat.save(out, "JPEG", quality=92)
        return out.getvalue()
    except Exception:
        logger.info("Foto no convertible para el mensajero", exc_info=True)
        return None


class MainChannelPublisher:
    def __init__(
        self, settings: Settings, relays: TelegramRelayRepository, client: RelayClient, *,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep, monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._settings = settings
        self._relays = relays
        self._client = client
        self._sleep, self._monotonic = sleep, monotonic

    def handles(self, chat_id: str | None) -> bool:
        return self._settings.telegram_relay_enabled and channel_kind(chat_id, self._settings) == "main"

    async def publish(
        self, bot, *, key: str, content: str, title: str, source: str, confirmed: bool = False,
        doubts_since: datetime | None = None, use_relay: bool = True, **post,
    ) -> str | None:
        """Como `send_deal_post`: el texto que salió, o None si no se publicó. Lo que
        pasó queda en `bot.last_*`, igual que si lo hubiera enviado él. Con `use_relay`
        en False (mensajero apagado), el bot, con el mismo encargo."""
        photo, usable = await self._photo(bot, post)
        health = await asyncio.to_thread(self._client.health) if usable and use_relay else None
        ready = health is not None and health.ready
        if not ready:
            logger.warning("Post del canal principal por el bot, sin iconos animados: %s", (
                "la foto no se puede pasar al mensajero" if not usable
                else "el mensajero está apagado" if not use_relay
                else health.reason if health else "el mensajero no responde"
            ))
        key = await self._relays.open(
            key, channel_id=str(post["chat_id"]), content=content, title=title, source=source,
            state=RELAY_CALLING if ready else RELAY_BOT, confirmed=confirmed, doubts_since=doubts_since,
        )
        if ready:
            caption = caption_for(post["text"], card_sent=bool(post["card"]), data=post["data"])
            answer = await self._call(key, health.base, post, caption, photo)
            if answer.state == SENT:
                await self._close(key, RELAY_CALLING, RELAY_SENT, answer.message_id)
                bot.record_delivery(answer.message_id)
                return caption
            if answer.state == DOUBTFUL:
                logger.warning("Entrega del mensajero dudosa (%s): no se repite desde aquí", answer.reason)
                await self._close(key, RELAY_CALLING, RELAY_DOUBTFUL, reason=answer.reason)
                bot.record_delivery(None, unknown=True)
                return caption
            logger.warning("El mensajero no lo ha publicado (%s): sale por el bot, sin iconos animados", answer.reason)
            if not await self._relays.move(key, {RELAY_CALLING}, RELAY_BOT, reason=answer.reason):
                raise RuntimeError("El encargo de Telegram cambió de estado: no se publica")
        return await self._by_bot(bot, key, post)

    async def _photo(self, bot, post: dict) -> tuple[bytes | None, bool]:
        """(foto, si se puede usar el mensajero)."""
        if post["card"]:
            return post["card"], True
        if post.get("card_only"):
            return None, False
        if not post["image_url"]:
            return None, True
        image = await asyncio.to_thread(bot.download_image, post["image_url"])
        photo = await asyncio.to_thread(_telegram_photo, image) if image else None
        return photo, photo is not None

    async def _call(self, key: str, base: str, post: dict, caption: str, photo: bytes | None) -> RelayAnswer:
        """Siempre termina en enviado, dudoso o rechazado."""
        try:
            answer = await asyncio.to_thread(
                self._client.send, key, channel=str(post["chat_id"]), text=caption,
                entities=post["entities_for"](caption), photo=photo, expires=time.time() + EXPIRES_SECONDS,
            )
        except Exception:
            logger.exception("Fallo llamando al mensajero")
            answer = None
        if answer is not None and answer.state in (SENT, DOUBTFUL, REJECTED):
            return answer
        return await self._cancel(key, base)

    async def _cancel(self, key: str, base: str) -> RelayAnswer:
        """Sin respuesta clara: pide que ya no salga y decide solo con lo que conteste."""
        reason = "sin respuesta"
        deadline = self._monotonic() + CANCEL_SECONDS
        while True:
            answer = await asyncio.to_thread(self._client.cancel, key)
            if answer is not None:
                if answer.state in (SENT, DOUBTFUL, REJECTED):
                    return answer
                if answer.state == CANCELLED:
                    # Otro arranque puede haber perdido la clave: su «anulado» no demuestra nada.
                    same = answer.base == base
                    return RelayAnswer(
                        REJECTED if same else DOUBTFUL, answer.base, reason="anulado" if same else "el mensajero se reinició"
                    )
                reason = answer.state
            if self._monotonic() >= deadline:
                return RelayAnswer(DOUBTFUL, base, reason=reason)
            await self._sleep(CANCEL_EVERY_SECONDS)

    async def _by_bot(self, bot, key: str, post: dict) -> str | None:
        try:
            sent = await asyncio.to_thread(send_deal_post, bot, **post)
        except BaseException:
            await self._close(key, RELAY_BOT, RELAY_UNKNOWN, reason="interrumpido")
            raise
        if sent is None:
            await self._close(key, RELAY_BOT, RELAY_FAILED, reason=getattr(bot, "last_error", None))
        elif in_doubt(bot, automatic=post.get("card_only", False)):
            # El bot no puede leer el canal: no hay nada que esperar.
            await self._close(key, RELAY_BOT, RELAY_UNKNOWN, reason=getattr(bot, "last_error", None))
        else:
            await self._close(key, RELAY_BOT, RELAY_SENT, getattr(bot, "last_message_id", None))
        return sent

    async def _close(
        self, key: str, before: str, after: str, message_id: int | None = None, reason: str | None = None,
    ) -> None:
        """El envío ya ha terminado: un fallo aquí no puede hacer que se repita. El
        encargo queda abierto y al acabar el plazo cuenta como sin confirmar."""
        try:
            await self._relays.move(key, {before}, after, message_id=message_id, reason=reason)
        except Exception:
            logger.exception("No se pudo cerrar el encargo de Telegram")


def build_main_channel_publisher(session: AsyncSession, settings: Settings) -> MainChannelPublisher:
    """Con sesiones propias: sus commits no tocan la transacción de quien publica."""
    return MainChannelPublisher(
        settings,
        TelegramRelayRepository(lambda: AsyncSession(bind=session.bind, expire_on_commit=False)),
        RelayClient(settings.telegram_relay_url, settings.telegram_relay_token),
    )
