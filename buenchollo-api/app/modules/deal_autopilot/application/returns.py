"""Mete en la cola automática lo que la revisión diaria encuentra de vuelta en oferta
(ADR-033). Es quien atiende el puerto `ReturnQueue` del catálogo."""

import logging
import re
from datetime import datetime, timedelta
from decimal import Decimal

from app.core.config import Settings
from app.modules.catalog.domain.offer_rules import is_drop
from app.modules.deal_autopilot.domain.ficha_text import quotes_offer
from app.modules.deal_autopilot.domain.identity import ProductIndex, ProductRef, title_keys
from app.modules.deal_autopilot.domain.models import MODE_OFF, RETURNED, UNSENT
from app.modules.deal_autopilot.domain.returns import (
    RETURN_TARGET,
    Ficha,
    highest_price,
    return_rules,
    return_score,
    return_window,
)
from app.modules.deal_autopilot.domain.rhythm import MADRID
from app.modules.deal_autopilot.domain.rules import Offer, Rules, offer_problems
from app.modules.deal_autopilot.infrastructure.repository import AutopilotRepository, SentDeal

logger = logging.getLogger(__name__)

# El plazo puede vencer justo después de una revisión: hay que llegar a la siguiente.
ONE_MORE_NIGHT = timedelta(days=2)

_ASIN = re.compile(r"^[A-Z0-9]{10}$")


def web_fields(ficha: Ficha, *, short: str, long: str) -> dict:
    """La ficha tal como la tiene el dueño. `short` y `long`, recién escritos, solo donde
    no hay nada suyo o donde cita un precio, un descuento o un cupón que ya no valen."""
    def text(own: str | None, new: str) -> str:
        return new if not own or quotes_offer(own, prices=ficha.prices, coupon=ficha.coupon_code) else own

    kept = {
        "title": ficha.title, "brand": ficha.brand, "image_url": ficha.image_url, "images": list(ficha.images),
        "shipping_info": ficha.shipping_info,
    }
    return {
        **{name: value for name, value in kept.items() if value},
        "short_description": text(ficha.short_description, short),
        "description": text(ficha.description, long),
        "category_id": ficha.category_id,
        "subcategory_id": ficha.subcategory_id,
        "show_keepa_chart": ficha.show_keepa_chart,
        "expires_at": ficha.expires_at,
    }


def _offer(deal) -> Offer:
    return Offer(
        asin=(deal.external_id or "").upper(), raw_title=deal.title, brand=deal.brand or "",
        price=float(deal.current_price),
        previous_price=float(deal.previous_price) if deal.previous_price else None, in_stock=True,
        ends_at=deal.expires_at,
    )


def _points(deal) -> float:
    offer = _offer(deal)
    return return_score(offer) if offer.previous_price and offer.previous_price > offer.price else 0.0


class ReturnedDeals:
    def __init__(self, repo: AutopilotRepository, settings: Settings):
        self.repo = repo
        self.rules = return_rules(Rules.from_settings(settings))
        self.repeat = timedelta(days=settings.autopilot_repeat_days)
        self.window = return_window(self.repeat)
        self.dated_per_day = settings.autopilot_dated_returns_per_day
        self._sent: list[SentDeal] | None = None

    async def propose(self, deal, now: datetime) -> bool:
        """True si ha entrado en la cola. Un fallo con uno no afecta a los demás."""
        try:
            async with self.repo.savepoint():
                reason = await self._propose(deal, now)
        except Exception:
            logger.exception("No se pudo poner en cola %s", deal.slug)
            return False
        logger.info("%s vuelve a estar en oferta: %s", deal.slug, reason or "en cola")
        return reason is None

    async def propose_dated(self, deals: list, now: datetime) -> list:
        """Los que vuelven tras terminar por fecha: al acabar una campaña de Amazon pueden ser
        decenas la misma noche. Entran los de más puntos que se puedan publicar, hasta el tope
        del día (de Madrid), aunque la revisión se repita. El resto no espera a mañana."""
        midnight = now.astimezone(MADRID).replace(hour=0, minute=0, second=0, microsecond=0)
        room = self.dated_per_day - await self.repo.dated_returns_since(midnight)
        entered = []
        for deal in sorted(deals, key=_points, reverse=True):
            if len(entered) >= room:
                break
            if await self.propose(deal, now):
                entered.append(deal)
        logger.info("Vuelven tras terminar por fecha: %d; a la cola, %d", len(deals), len(entered))
        return entered

    async def _propose(self, deal, now: datetime) -> str | None:
        """Por qué no entra, o None si ha entrado."""
        asin = (deal.external_id or "").upper()
        if not _ASIN.match(asin) or deal.category is None or not (deal.image_url or deal.images):
            return "ficha incompleta"
        past = await self.repo.past_of(deal.id)
        if past.pending:
            return "ya está programado"
        # Solo lo trae antes otra programación suya que tampoco salió, posterior a quitarlo.
        removed_until = await self.repo.removed_until(asin, now)
        if removed_until and not (past.cancelled_at and past.cancelled_at > removed_until - self.repeat):
            return "lo quitó el dueño de la cola"
        origin = UNSENT if past.cancelled_at and past.published_at is None else RETURNED
        published_at = past.published_at or (deal.created_at if origin == RETURNED else None)
        # Los avisos antiguos a Admin los reenviaba el dueño a mano: cuentan como publicados.
        last = max((at for at in (published_at, past.noticed_at) if at is not None), default=None)
        if last is not None and now - last < self.window:
            return f"publicado hace menos de {self.window.days} días"
        offer = _offer(deal)
        today = now.astimezone(MADRID).date()
        seen = await self.repo.seen_prices([asin], today)
        if problems := offer_problems(offer, self.rules, None, now, seen.get(asin)):
            return problems[0]
        # Si ha vuelto después de publicarse, no hace falta que esté más barato que entonces.
        last_price = min((
            sent.price for sent in await self._last_sent(deal.id, past.ref)
            if past.came_back_at is None or past.came_back_at <= sent.at
        ), default=None)
        if last_price is not None and not is_drop(last_price, deal.current_price, await self.repo.review_config()):
            return "no ha bajado desde que se publicó"
        entered = await self.repo.upsert_return({
            "asin": asin,
            "title": deal.title[:200],
            "raw_title": deal.title,
            "title_keys": title_keys(offer.brand, deal.title),
            "brand": offer.brand[:100] or None,
            "target": RETURN_TARGET,
            "family": deal.category.slug[:60],
            "price": offer.price,
            "previous_price": offer.previous_price,
            "discount_pct": round(offer.discount or 0),
            "score": return_score(offer),
            # Solo la categoría: los textos se escriben al ir a publicarlo.
            "copy": {"category_id": deal.category_id, "subcategory_id": deal.subcategory_id},
            "origin": origin,
            "deal_id": deal.id,
            "last_published_at": published_at,
            "max_price": highest_price(Decimal(str(deal.current_price)), last_price),
        }, now)
        if not entered:
            return "ya reservado para salir"
        await self.repo.look_again()
        return None

    async def _last_sent(self, deal_id: str, ref: ProductRef) -> list[SentDeal]:
        """La última publicación de la ficha y la última del producto, él o una variante, que
        puede tener otro precio normal (55" y 65"). Por cualquier vía."""
        if self._sent is None:  # una vez por revisión (ADR-028)
            self._sent = await self.repo.sent_deals()
        own = [sent for sent in self._sent if sent.deal_id == deal_id]
        product = [sent for sent in self._sent if ref in ProductIndex([sent.ref])]
        return own + sorted(product, key=lambda sent: sent.at)[-1:]

    async def pending(self, now: datetime) -> list[str]:
        """Los que siguen en oferta y aún no se han podido proponer: no habían cumplido el
        plazo, se cortó la noche en que volvieron o no salieron al programarlos de nuevo."""
        return await self.repo.pending_returns(now, since=now - self.window - ONE_MORE_NIGHT)

    async def keep_alive(self, now: datetime) -> None:
        """Cierra los que ya han salido por otra vía. Los demás, si siguen en oferta tras la
        revisión, aguantan otro día en la cola (14 como mucho); con el automático parado, no."""
        await self.repo.close_published_returns(now)
        state = await self.repo.state()
        if state is None or state.mode == MODE_OFF:
            return
        if await self.repo.renew_returns(now, on_since=state.mode_changed_at):
            await self.repo.look_again()
