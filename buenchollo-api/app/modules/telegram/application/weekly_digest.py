"""«Los chollos de la semana»: qué lleva el resumen de los domingos y cómo se escribe.

Los 10 activos con más descuento publicados por primera vez en los 7 días naturales
anteriores (hora de Madrid): la lista de `deals.application.weekly_top`, con el precio
de ahora (`weekly_prices.py`). El post es un collage con la foto, el número, el precio y
el descuento de cada uno, y el texto como pie de foto, con cada enlace de afiliado
detrás de «Ver en Amazon». La versión de WhatsApp lleva los mismos con la URL a la vista.

Un chollo nunca se quita por falta de espacio: se acorta el texto. El envío al canal
principal está en `weekly_publication.py`.
"""

import asyncio
import logging
import re
from concurrent.futures import ThreadPoolExecutor, wait
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone

from app.core.config import Settings
from app.modules.deals.application.weekly_top import weekly_ranking
from app.modules.deals.domain.price_reference import has_recommended_price
from app.modules.deals.domain.week import WeekWindow, week_window
from app.modules.products.infrastructure.amazon_client import MAX_ITEMS_PER_REQUEST, AmazonProductClient
from app.modules.telegram.application.deal_photo import store_name_of
from app.modules.telegram.application.post_generator import (
    AMAZON_LINK_ICON, LINK_EMOJI, LINK_TEXT, TelegramPostGenerator, _format_price_es, link_icon_for,
)
from app.modules.telegram.application.weekly_collage import CollageItem, build_collage
from app.modules.telegram.application.weekly_prices import DigestPrices, PriceSource, with_current_prices
from app.modules.telegram.application.whatsapp_formatter import to_whatsapp_text
from app.modules.telegram.infrastructure.telegram_bot import TelegramBot

logger = logging.getLogger(__name__)

WEEKLY_DIGEST_LIMIT = 10
# La cola de WhatsApp corta en 4000 caracteres, y su versión añade algunos.
MAX_TEXT_LENGTH = 3800

_MONTHS = [
    "", "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
]


def week_label(window: WeekWindow) -> str:
    """«16–22 de noviembre» o «26 de noviembre – 2 de diciembre»."""
    start, end = window.first_day, window.last_day
    if start.month == end.month:
        return f"{start.day}–{end.day} de {_MONTHS[end.month]}"
    return f"{start.day} de {_MONTHS[start.month]} – {end.day} de {_MONTHS[end.month]}"


# El número del top en emoji (el mismo que lleva cada tarjeta del collage).
_KEYCAPS = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣", "🔟"]


def number_emoji(position: int) -> str:
    return _KEYCAPS[position - 1] if 1 <= position <= len(_KEYCAPS) else f"{position}."


def _discount(deal) -> int | None:
    price = float(deal.current_price)
    previous = float(deal.previous_price) if deal.previous_price else None
    discount = deal.discount_percentage
    if not discount and previous and previous > price:
        discount = round((1 - price / previous) * 100)
    return discount or None


def _title(deal) -> str:
    return " ".join(deal.title.split())


def _shorten(title: str, max_chars: int | None) -> str:
    if max_chars is None or len(title) <= max_chars:
        return title
    cut = title[: max_chars - 1]
    if title[max_chars - 1] != " ":
        words = cut.rpartition(" ")[0]
        if len(words) >= max_chars * 0.6:  # si no, la palabra a medias dice más
            cut = words
    return cut.rstrip(" ,.-(") + "…"


def _ficha(deal, site_url: str) -> str:
    return f"{site_url.rstrip('/')}/chollo/{deal.slug}"


def _link(deal, site_url: str) -> str:
    return deal.affiliate_url or _ficha(deal, site_url)


def _deal_block(
    position: int, deal, link: str, *, with_previous: bool = True, title_max: int | None = None,
) -> str:
    """`link`: la URL o, si va escondida, el texto que la lleva detrás."""
    price = float(deal.current_price)
    previous = float(deal.previous_price) if deal.previous_price else None
    discount = _discount(deal)
    line = f"💶 {_format_price_es(price)} €"
    if discount:
        line += f" | -{discount} %"
    if with_previous and previous and previous > price:
        line += f" | {'PVP' if has_recommended_price(deal) else 'antes'}: {_format_price_es(previous)} €"
    return f"{number_emoji(position)} {_shorten(_title(deal), title_max)}\n{line}\n{LINK_EMOJI} {link}\n\n"


def _header(window: WeekWindow) -> str:
    return f"📅 Los chollos de la semana · {week_label(window)}\n\n"


_FOOTER = f"🔗 {LINK_TEXT}\n\n"


# De más a menos completo: (título, URL). Una URL más larga se cambia por la de la ficha.
_FULL_LEVELS = ((None, None), (80, None), (40, None), (40, 200))


def build_weekly_digest(deals: list, window: WeekWindow, site_url: str) -> str | None:
    """Texto completo, con las URL a la vista: el de WhatsApp, que no sabe esconderlas,
    y el que se registra. También lleva siempre todos los chollos."""
    if not deals:
        return None
    for title_max, url_max in _FULL_LEVELS:
        body = ""
        for position, deal in enumerate(deals, 1):
            link = _link(deal, site_url)
            if url_max and len(link) > url_max:
                link = _ficha(deal, site_url)
            body += _deal_block(position, deal, link, title_max=title_max)
        text = _header(window) + body + _FOOTER
        if len(text) <= MAX_TEXT_LENGTH:
            break
    return text


# Telegram limita a 1024 caracteres (UTF-16) el texto que acompaña a una foto. La URL
# de un enlace detrás de un texto no cuenta.
CAPTION_LIMIT = 1024
# El precio anterior se quita solo si, con él, los títulos quedarían por debajo de esto.
MIN_TITLE = 24


def _utf16_len(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def _link_label(deal) -> str:
    if not deal.affiliate_url:
        return "Ver en la web"
    if link_icon_for(deal.affiliate_url) == AMAZON_LINK_ICON:
        return "Ver en Amazon"
    store = store_name_of(deal)
    return f"Ver en {store}" if store and len(store) <= 20 else "Ver oferta"


def build_caption(deals: list, window: WeekWindow, site_url: str) -> str | None:
    """Texto junto al collage, con todos los chollos y los enlaces ocultos (los pone
    `digest_entities`). Si no cabe, se acortan los títulos lo justo; nunca se quita uno."""
    if not deals:
        return None
    longest = max(len(_title(deal)) for deal in deals)
    levels = [(True, chars) for chars in range(longest, min(longest, MIN_TITLE) - 1, -1)]
    levels += [(False, chars) for chars in range(longest, 0, -1)]
    for with_previous, title_max in levels:
        body = "".join(
            _deal_block(i, deal, _link_label(deal), with_previous=with_previous, title_max=title_max)
            for i, deal in enumerate(deals, 1)
        )
        text = (_header(window) + body + _FOOTER).rstrip()
        if _utf16_len(text) <= CAPTION_LIMIT:
            break
    return text


def digest_entities(
    build_entities: Callable[[str], list[dict]], deals: list, site_url: str,
) -> Callable[[str], list[dict]]:
    """Las entidades de siempre (iconos animados y negrita) más el enlace de cada chollo
    detrás de su texto, con el icono de su tienda."""
    def entities_for(text: str) -> list[dict]:
        entities = build_entities(text)
        lines = (m.start() for m in re.finditer(f"^{LINK_EMOJI} ", text, re.M))
        for deal, start in zip(deals, lines):
            offset, label = _utf16_len(text[:start]), text[start + len(LINK_EMOJI) + 1 :].partition("\n")[0]
            url = _link(deal, site_url)
            for entity in entities:
                if entity["type"] == "custom_emoji" and entity["offset"] == offset:
                    entity["custom_emoji_id"] = link_icon_for(url, store_name_of(deal))
            entities.append({
                "type": "text_link", "offset": offset + _utf16_len(f"{LINK_EMOJI} "), "length": _utf16_len(label), "url": url,
            })
        return entities

    return entities_for


def whatsapp_version(telegram_text: str) -> str:
    """La versión WhatsApp de los posts, con la cabecera y los títulos en negrita."""
    lines = to_whatsapp_text(telegram_text).split("\n")
    for i, line in enumerate(lines):
        for emoji in _KEYCAPS:
            if line.startswith(f"{emoji} "):
                lines[i] = f"{emoji} *{line[len(emoji) + 1:].replace('*', '')}*"
                break
    if lines and lines[0]:
        lines[0] = f"*{lines[0]}*"
    return "\n".join(lines)


@dataclass
class WeeklyDigest:
    # Pie de foto del collage, con los enlaces ocultos.
    telegram_text: str | None
    whatsapp_text: str | None
    window: WeekWindow
    # Los que van en el mensaje, en orden.
    deals: list = field(default_factory=list)
    # El mismo resumen con las URL a la vista.
    full_text: str | None = None

    @property
    def count(self) -> int:
        return len(self.deals)

    @property
    def title(self) -> str:
        return f"Los chollos de la semana · {week_label(self.window)}"


# Tiempo máximo para bajar todas las fotos del collage (en paralelo): una tienda
# lenta deja su hueco con «Sin imagen» en vez de retrasar el resumen.
COLLAGE_DOWNLOAD_SECONDS = 25


def _download_all(urls: list[str | None], download: Callable[[str], bytes | None]) -> list[bytes | None]:
    pool = ThreadPoolExecutor(max_workers=max(1, len(urls)))
    futures = [pool.submit(download, url) if url else None for url in urls]
    done, _ = wait([f for f in futures if f is not None], timeout=COLLAGE_DOWNLOAD_SECONDS)
    pool.shutdown(wait=False, cancel_futures=True)
    images: list[bytes | None] = []
    for future in futures:
        try:
            images.append(future.result() if future is not None and future in done else None)
        except Exception:
            logger.warning("Resumen semanal: no se pudo bajar la foto de un chollo", exc_info=True)
            images.append(None)
    return images


def collage_items(deals: list, download: Callable[[str], bytes | None]) -> list[CollageItem]:
    images = _download_all([deal.image_url for deal in deals], download)
    items = []
    for position, (deal, image) in enumerate(zip(deals, images), start=1):
        price = f"{_format_price_es(float(deal.current_price))} €"
        items.append(CollageItem(position, image, price, _discount(deal), deal.title))
    return items


def build_digest_collage(digest: WeeklyDigest, download: Callable[[str], bytes | None]) -> bytes | None:
    """JPEG con la foto y el número de cada chollo del resumen (None si no hay)."""
    if not digest.deals:
        return None
    subtitle = f"{week_label(digest.window)}  ·  buenchollotech.com"
    return build_collage(collage_items(digest.deals, download), "LOS CHOLLOS DE LA SEMANA", subtitle)


class WeeklyDigestService:
    """Prepara el resumen. No envía nada."""

    def __init__(
        self,
        deal_repo,
        prices: PriceSource,
        build_entities: Callable[[str], list[dict]],
        download_image: Callable[[str], bytes | None],
        site_url: str,
        guard=None,
    ):
        self.deal_repo = deal_repo
        self.prices = prices
        self.build_entities = build_entities
        self.download_image = download_image
        self.site_url = site_url
        self.guard = guard

    async def preview(self, now: datetime | None = None) -> WeeklyDigest:
        """El resumen tal y como saldría ahora. Lanza si Amazon no deja comprobar los precios."""
        now = now or datetime.now(timezone.utc)
        window = week_window(now)
        deals = await self._best(now)
        if len(deals) < WEEKLY_DIGEST_LIMIT:
            logger.warning(
                "Resumen semanal: solo hay %d chollos de la semana que se puedan publicar", len(deals)
            )
        full = build_weekly_digest(deals, window, self.site_url)
        return WeeklyDigest(
            build_caption(deals, window, self.site_url),
            whatsapp_version(full) if full else None,
            window,
            deals,
            full_text=full,
        )

    async def _best(self, now: datetime) -> list:
        """Los 10 mejores que siguen valiendo. El que ya no, deja su sitio al siguiente."""
        valid: list = []
        batch: list = []
        prices = DigestPrices(self.prices)

        async def check() -> None:
            valid.extend(await asyncio.to_thread(with_current_prices, batch[:], prices))
            batch.clear()

        async for deal in weekly_ranking(self.deal_repo, self.guard, now):
            batch.append(deal)
            if len(batch) == MAX_ITEMS_PER_REQUEST:
                await check()
                # Los que faltan tienen como mucho el descuento de este: uno que ha subido
                # de precio no puede quitarles el sitio.
                floor = _discount(deal) or 0
                if sum((_discount(v) or 0) >= floor for v in valid) >= WEEKLY_DIGEST_LIMIT:
                    break
        if batch:
            await check()
        valid.sort(key=lambda deal: _discount(deal) or 0, reverse=True)
        return valid[:WEEKLY_DIGEST_LIMIT]

    def entities_for(self, digest: WeeklyDigest) -> Callable[[str], list[dict]]:
        return digest_entities(self.build_entities, digest.deals, self.site_url)

    def collage(self, digest: WeeklyDigest) -> bytes | None:
        try:
            return build_digest_collage(digest, self.download_image)
        except Exception:
            logger.exception("No se pudo generar el collage del resumen semanal")
            return None


def build_weekly_digest_service(session, settings: Settings) -> WeeklyDigestService:
    from app.modules.affiliates.application.programs import PublicationGuard
    from app.modules.affiliates.infrastructure.repository import AffiliateRepository
    from app.modules.deals.infrastructure.repository import DealRepository

    return WeeklyDigestService(
        deal_repo=DealRepository(session),
        prices=AmazonProductClient(settings),
        build_entities=TelegramPostGenerator(settings=settings).build_entities,
        download_image=TelegramBot(settings.telegram_bot_token).download_image,
        site_url=settings.public_site_url,
        guard=PublicationGuard(AffiliateRepository(session)),
    )
