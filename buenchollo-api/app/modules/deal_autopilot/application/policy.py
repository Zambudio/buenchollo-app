"""Reglas de última hora de una programación automática: las aplica el worker de
programaciones a través de su puerto `AutoDealPolicy`."""

import logging
from datetime import datetime, timedelta

from app.core.config import Settings
from app.modules.catalog.infrastructure.repository import CatalogRepository
from app.modules.deal_autopilot.application.health import record_failure
from app.modules.deal_autopilot.domain.identity import ProductRef, title_keys
from app.modules.deal_autopilot.domain.models import DISCARDED, MODE_LIVE, READY
from app.modules.deal_autopilot.domain.rhythm import SEND_DELAY, RhythmPolicy, clashes_with_manual, in_window
from app.modules.deal_autopilot.domain.rules import REPEATED, Offer, Rules, offer_problems
from app.modules.deal_autopilot.infrastructure.repository import AutopilotRepository
from app.modules.deals.application.deal_service import DealService
from app.modules.deals.infrastructure.repository import DealRepository
from app.modules.products.application.preview_product_from_url import ProductProviderBusyError
from app.modules.products.domain.entities import ProductPreview
from app.modules.scheduled_deals.application.auto_release import release_auto
from app.modules.scheduled_deals.domain.models import ScheduledDeal
from app.modules.scheduled_deals.infrastructure.repository import ScheduledDealRepository

logger = logging.getLogger(__name__)

# Pasado este retraso (el servicio estuvo parado) ya no se publica: vuelve a la cola.
MAX_LATENESS = timedelta(minutes=15)
MAX_ATTEMPTS = 3
RETRY_AFTER = timedelta(minutes=30)
# Lo descartado por precio o stock puede volver a mirarse horas después.
DISCARDED_FOR = timedelta(hours=12)

MODE_CHANGED = "modo_cambiado"
LATE = "tarde"
AMAZON = "amazon"
TELEGRAM = "telegram"
NEAR_MANUAL = "manual_cerca"
PRICE_UP = "precio_ha_subido"
REFERENCE_CHANGED = "precio_anterior_ha_cambiado"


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
        await record_failure(self.repo, f"Amazon no responde al publicar ({type(exc).__name__})", now)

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
        problems = offer_problems(offer, self.rules, None, now)
        if problems:
            return problems[0]
        if float(product.current_price) > float(scheduled.offer_price) * 1.10:
            return PRICE_UP
        # La tarjeta enseña el precio anterior guardado: tiene que seguir siendo el de Amazon.
        if abs(float(product.original_price) - float(scheduled.regular_price or 0)) > 0.01:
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
        taken = await self.repo.taken_products(now, self.repeat, exclude_deal_id=scheduled.deal_id)
        if await self._ref(scheduled) in taken:
            return REPEATED
        return None

    async def _ref(self, scheduled: ScheduledDeal) -> ProductRef:
        candidate = await self.repo.candidate_for(scheduled.id)
        brand = getattr(scheduled.deal, "brand", None) or ""
        keys = title_keys(brand, scheduled.title)
        if candidate is None:
            return ProductRef(scheduled.asin or "", None, tuple(keys))
        return ProductRef(candidate.asin, candidate.parent_asin, tuple({*candidate.title_keys, *keys}))

    async def released(self, scheduled: ScheduledDeal, reason: str, now: datetime) -> None:
        candidate = await self.repo.candidate_for(scheduled.id)
        await release_auto(self.scheduled_repo, self.deal_service, scheduled)
        if reason == TELEGRAM:
            await record_failure(self.repo, "Telegram no aceptó la publicación", now)
        if candidate is None:
            return
        attempts = candidate.attempts + (reason == TELEGRAM)
        if reason in (MODE_CHANGED, LATE, AMAZON, NEAR_MANUAL):
            values = {"status": READY, "not_before": None}
        elif reason == TELEGRAM and attempts < MAX_ATTEMPTS:
            values = {"status": READY, "not_before": now + RETRY_AFTER}
        else:
            keep = self.repeat if reason in (REPEATED, TELEGRAM) else DISCARDED_FOR
            values = {"status": DISCARDED, "discard_reason": reason, "not_before": now + keep}
        await self.repo.update_candidate(candidate.id, scheduled_deal_id=None, attempts=attempts, **values)


def build_auto_policy(session, settings: Settings) -> AutopilotPolicy:
    return AutopilotPolicy(
        AutopilotRepository(session),
        ScheduledDealRepository(session),
        DealService(DealRepository(session), catalog=CatalogRepository(session)),
        settings,
    )
