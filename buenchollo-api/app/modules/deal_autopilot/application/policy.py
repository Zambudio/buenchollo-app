"""Reglas de última hora de una programación automática: las aplica el worker de
programaciones a través de su puerto `AutoDealPolicy`."""

import logging
from datetime import datetime, timedelta

from app.core.config import Settings
from app.modules.catalog.infrastructure.repository import CatalogRepository
from app.modules.deal_autopilot.application.health import record_failure
from app.modules.deal_autopilot.application.returns import web_fields
from app.modules.deal_autopilot.domain.identity import ProductRef, title_keys
from app.modules.deal_autopilot.domain.models import DISCARDED, MODE_LIVE, READY
from app.modules.deal_autopilot.domain.returns import return_rules, return_window
from app.modules.deal_autopilot.domain.rhythm import (
    SEND_DELAY,
    RhythmPolicy,
    clashes_with_manual,
    in_window,
    similar_window,
)
from app.modules.deal_autopilot.domain.rules import (
    ENDED,
    MAX_RISE,
    REPEATED,
    SELLER_CHANGED,
    Offer,
    Rules,
    offer_problems,
    seller_changed,
)
from app.modules.deal_autopilot.infrastructure.repository import AutopilotRepository
from app.modules.deals.application.deal_service import DealService
from app.modules.deals.domain.price_reference import AMAZON_WAS_PRICE, amazon_reference
from app.modules.deals.infrastructure.repository import DealRepository
from app.modules.products.application.preview_product_from_url import ProductProviderBusyError
from app.modules.products.domain.entities import ProductPreview
from app.modules.scheduled_deals.application.auto_release import apply_auto_data, release_auto
from app.modules.scheduled_deals.domain.models import ScheduledDeal
from app.modules.scheduled_deals.infrastructure.repository import ScheduledDealRepository

logger = logging.getLogger(__name__)

# Pasado este retraso (el servicio estuvo parado) ya no se publica: vuelve a la cola.
MAX_LATENESS = timedelta(minutes=15)
MAX_ATTEMPTS = 3
RETRY_AFTER = timedelta(minutes=30)
# Lo descartado por precio o stock puede volver a mirarse horas después.
DISCARDED_FOR = timedelta(hours=12)

# Holgura al volver a mirar solo lo que ha cambiado.
RECHECK_MARGIN = timedelta(minutes=5)

MODE_CHANGED = "modo_cambiado"
LATE = "tarde"
AMAZON = "amazon"
TELEGRAM = "telegram"
CARD = "tarjeta"
SEND_FAILURES = {TELEGRAM: "Telegram no aceptó la publicación", CARD: "No se pudo generar la tarjeta de oferta"}
NEAR_MANUAL = "manual_cerca"
SIMILAR = "casi_igual"
PRICE_UP = "precio_ha_subido"
REFERENCE_CHANGED = "precio_anterior_ha_cambiado"


def is_returned(scheduled: ScheduledDeal) -> bool:
    """¿Es un chollo del dueño que vuelve (ADR-033)?"""
    return bool((scheduled.auto_data or {}).get("returned"))


class AutopilotPolicy:
    def __init__(self, repo: AutopilotRepository, scheduled_repo: ScheduledDealRepository, deal_service: DealService,
                 settings: Settings):
        self.repo = repo
        self.scheduled_repo = scheduled_repo
        self.deal_service = deal_service
        self.settings = settings
        self.rules = Rules.from_settings(settings)
        self.rhythm = RhythmPolicy.from_settings(settings)
        self.repeat = timedelta(days=settings.autopilot_repeat_days)
        self.similar = timedelta(hours=settings.autopilot_similar_hours)

    async def before_check(self, scheduled: ScheduledDeal, now: datetime) -> str | None:
        if await self.repo.mode() != MODE_LIVE:
            return MODE_CHANGED
        if now - scheduled.scheduled_at > MAX_LATENESS or not in_window(now, self.rhythm):
            return LATE
        if not await self.repo.take_amazon_call(self.settings.autopilot_amazon_daily_limit, now):
            return AMAZON
        return None

    async def amazon_failed(self, exc: Exception, now: datetime) -> None:
        if isinstance(exc, ProductProviderBusyError) and exc.rate_limited:
            await self.repo.back_off_amazon(now)
        await record_failure(self.repo, f"Amazon no responde al publicar ({type(exc).__name__})", now, sending=True)

    def rejects(self, scheduled: ScheduledDeal, product: ProductPreview | None, now: datetime) -> str | None:
        if product is None:
            return "sin_stock"
        offer = Offer(
            asin=scheduled.asin or "",
            raw_title=scheduled.title,
            price=product.current_price,
            previous_price=product.original_price,
            in_stock=product.in_stock,
        )
        # El plazo mínimo de la oferta ya se comprobó al prepararla.
        rules = return_rules(self.rules) if is_returned(scheduled) else self.rules
        problems = offer_problems(offer, rules, None, now)
        if problems:
            return problems[0]
        if seller_changed((scheduled.auto_data or {}).get("seller_id"), product.seller_id):
            return SELLER_CHANGED
        highest = float(scheduled.offer_price) * MAX_RISE
        if is_returned(scheduled):
            highest = min(highest, scheduled.auto_data["returned"]["max_price"])
        if float(product.current_price) > highest:
            return PRICE_UP
        # La tarjeta enseña el precio anterior guardado: tiene que seguir siendo el de Amazon.
        if abs(float(product.original_price) - float(scheduled.regular_price or 0)) > 0.01:
            return REFERENCE_CHANGED
        # Y tiene que seguir siendo lo que dice la tarjeta.
        if ((scheduled.auto_data or {}).get("reference_type") == AMAZON_WAS_PRICE
                and amazon_reference(product.reference_basis) != AMAZON_WAS_PRICE):
            return REFERENCE_CHANGED
        return None

    async def conflict(self, scheduled: ScheduledDeal, now: datetime) -> str | None:
        """Con el turno de programaciones cogido: nada puede cambiar hasta el commit."""
        if await self.repo.mode() != MODE_LIVE:
            return MODE_CHANGED
        gap = self.rhythm.manual_gap
        if clashes_with_manual(now, await self.repo.manual_times(now - gap, now + gap), self.rhythm):
            return NEAR_MANUAL
        last = await self.repo.last_published_at()
        if last is not None and now - last < gap - SEND_DELAY:
            return NEAR_MANUAL
        # Lo anterior ya se comprobó al programarla, con el mismo turno cogido.
        returned = is_returned(scheduled)
        if returned and await self.repo.ficha(scheduled.deal_id) is None:
            return ENDED  # el dueño la ha dado por terminada
        taken = await self.repo.taken_products(
            now, return_window(self.repeat) if returned else self.repeat, exclude_deal_id=scheduled.deal_id,
            changed_since=scheduled.created_at - RECHECK_MARGIN, returned=returned,
        )
        if await self._ref(scheduled) in taken:
            return REPEATED
        return SIMILAR if await self._like_another(scheduled) else None

    async def _like_another(self, scheduled: ScheduledDeal) -> bool:
        if not self.similar:
            return False
        own = await self.repo.kind_of_scheduled(scheduled.id)
        near = await self.repo.kinds_around(
            *similar_window(scheduled.scheduled_at, self.similar), exclude_deal_id=scheduled.deal_id
        )
        return own is not None and any(own.like(kind) for kind in near)

    async def _ref(self, scheduled: ScheduledDeal) -> ProductRef:
        candidate = await self.repo.candidate_for(scheduled.id)
        brand = getattr(scheduled.web, "brand", None) or ""
        keys = title_keys(brand, scheduled.title)
        if candidate is None:
            return ProductRef(scheduled.asin or "", None, tuple(keys))
        return ProductRef(candidate.asin, candidate.parent_asin, tuple({*candidate.title_keys, *keys}))

    def doubts_since(self, scheduled: ScheduledDeal) -> datetime | None:
        """Uno que vuelve se repite a propósito: solo lo frena una duda dentro de su plazo."""
        return scheduled.scheduled_at - return_window(self.repeat) if is_returned(scheduled) else None

    async def publishing(self, scheduled: ScheduledDeal) -> None:
        """Ha salido: ahora sí se actualiza la ficha que reaprovecha. En uno que vuelve,
        con lo que el dueño haya corregido desde que se programó; si lo corregido cita la
        oferta, con el texto nuevo y no con el que él quiso cambiar."""
        latest = {"current_price": float(scheduled.offer_price), "discount_percentage": scheduled.discount_percentage}
        if is_returned(scheduled) and (ficha := await self.repo.ficha(scheduled.deal_id)):
            written = scheduled.auto_data["returned"]
            latest |= web_fields(ficha, short=written["short"], long=written["long"])
        await apply_auto_data(self.deal_service, scheduled, **latest)

    async def released(self, scheduled: ScheduledDeal, reason: str, now: datetime) -> None:
        candidate = await self.repo.candidate_for(scheduled.id)
        await release_auto(self.scheduled_repo, self.deal_service, scheduled)
        await self.repo.look_again()
        if reason in SEND_FAILURES:
            await record_failure(self.repo, SEND_FAILURES[reason], now, sending=True)
        if candidate is None:
            return
        attempts = candidate.attempts + (reason in SEND_FAILURES)
        if reason in (MODE_CHANGED, LATE, AMAZON, NEAR_MANUAL, SIMILAR):
            values = {"status": READY, "not_before": None}
        elif reason in SEND_FAILURES and attempts < MAX_ATTEMPTS:
            values = {"status": READY, "not_before": now + RETRY_AFTER}
        else:
            keep = self.repeat if reason in (REPEATED, *SEND_FAILURES) else DISCARDED_FOR
            values = {"status": DISCARDED, "discard_reason": reason, "not_before": now + keep}
        await self.repo.update_candidate(candidate.id, scheduled_deal_id=None, attempts=attempts, **values)


def build_auto_policy(session, settings: Settings) -> AutopilotPolicy:
    return AutopilotPolicy(
        AutopilotRepository(session),
        ScheduledDealRepository(session),
        DealService(DealRepository(session), catalog=CatalogRepository(session)),
        settings,
    )
