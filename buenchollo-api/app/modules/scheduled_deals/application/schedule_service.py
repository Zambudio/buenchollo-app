from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
from urllib.parse import urlparse

from app.core.discount import ensure_discount
from app.modules.deals.application.deal_service import DealService
from app.modules.deals.domain.duplicates import classify_existing_deal
from app.modules.deals.domain.exceptions import DealNotFound
from app.modules.deals.domain.price_reference import AMAZON_LIST_PRICE
from app.modules.scheduled_deals.domain.exceptions import (
    DealAlreadyScheduled,
    InvalidSchedule,
    ScheduledDealBeingSent,
    ScheduledDealNotEditable,
    ScheduledDealNotFound,
)
from app.modules.scheduled_deals.application.auto_release import AutoScheduleCoordinator, apply_auto_data, release_auto, snapshot, to_json
from app.modules.scheduled_deals.domain.models import ORIGIN_AUTO, ORIGIN_MANUAL, ScheduledDeal, ScheduledDealStatus
from app.modules.scheduled_deals.infrastructure.repository import ScheduledDealRepository
from app.modules.telegram.application.post_generator import TelegramPostGenerator


class ScheduleService:
    PUBLICATION_TIMEZONE = ZoneInfo("Europe/Madrid")
    PUBLICATION_HOURS = range(8, 23, 2)

    def __init__(
        self,
        repo: ScheduledDealRepository,
        deal_service: DealService,
        coordinator: AutoScheduleCoordinator | None = None,
    ):
        """`coordinator` hace que lo programado a mano mande sobre lo automático."""
        self.repo = repo
        self.deal_service = deal_service
        self.coordinator = coordinator

    @staticmethod
    def _as_utc(value: datetime) -> datetime:
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    def _validate_future(self, value: datetime) -> datetime:
        scheduled_at = self._as_utc(value)
        if scheduled_at <= datetime.now(timezone.utc):
            raise InvalidSchedule("La fecha programada debe estar en el futuro")
        if scheduled_at.minute % 5 != 0 or scheduled_at.second != 0 or scheduled_at.microsecond != 0:
            raise InvalidSchedule("La fecha programada debe ajustarse a intervalos de 5 minutos")
        return scheduled_at

    def _validate_before_expiry(
        self, scheduled_at: datetime, expires_at: datetime | None
    ) -> None:
        if expires_at and scheduled_at >= self._as_utc(expires_at):
            raise InvalidSchedule(
                "La fecha programada debe ser anterior a la caducidad del chollo"
            )

    @staticmethod
    def _telegram_text(data: dict) -> str:
        if data.get("telegram_text"):
            return data["telegram_text"]
        return TelegramPostGenerator().generate_text(
            title=data["title"],
            current_price=float(data["offer_price"]),
            previous_price=data.get("regular_price"),
            discount_pct=data.get("discount_percentage"),
            description=data.get("short_description") or data.get("description_web"),
            affiliate_url=data["affiliate_url"],
            expires_at=data.get("expires_at").isoformat() if data.get("expires_at") else None,
        )

    @staticmethod
    def _web_ready(data: dict) -> bool:
        affiliate_url = urlparse(data.get("affiliate_url") or "")
        return bool(
            data.get("asin")
            and data.get("category_id")
            and affiliate_url.scheme in {"http", "https"}
            and affiliate_url.netloc
            and float(data.get("offer_price") or 0) > 0
            and (
                data.get("regular_price") is None
                or float(data["regular_price"]) > float(data["offer_price"])
            )
        )

    @staticmethod
    def _keeps_published(scheduled: ScheduledDeal) -> bool:
        """Programación de un chollo ya publicado («Programar de nuevo»): su
        ficha sigue en la web y la programación solo lo relanza a las redes."""
        return getattr(scheduled.deal, "status", None) == "active"

    async def _reusable(self, deal_id: str, asin: str | None):
        """Chollo y programación previa que se reaprovechan. Nunca dos
        programaciones pendientes del mismo chollo: la fila del chollo queda
        bloqueada hasta el commit, así que una petición simultánea espera y
        luego ve la programación pendiente (DealAlreadyScheduled) en vez de
        crear otra o sobrescribir esta."""
        deal = await self.deal_service.repo.get_by_id(deal_id, for_update=True)
        if deal is None:
            raise DealNotFound(deal_id)
        if asin and deal.external_id and deal.external_id != asin:
            raise InvalidSchedule("El chollo que se reaprovecha es de otro producto")
        previous = await self.repo.get_by_deal_id(deal_id)
        pending = previous is not None and previous.status == ScheduledDealStatus.SCHEDULED
        if classify_existing_deal(deal.status, pending) == "scheduled":
            raise DealAlreadyScheduled()
        return deal, previous

    @staticmethod
    def _ensure_editable(scheduled: ScheduledDeal) -> None:
        if scheduled.status != ScheduledDealStatus.SCHEDULED:
            raise ScheduledDealNotEditable()
        if getattr(scheduled, "claimed_at", None) is not None:
            raise ScheduledDealBeingSent()

    async def create(self, data: dict, user_id: str, *, origin: str = ORIGIN_MANUAL) -> ScheduledDeal:
        data = dict(data)
        data["scheduled_at"] = self._validate_future(data["scheduled_at"])
        self._validate_before_expiry(data["scheduled_at"], data.get("expires_at"))
        if origin == ORIGIN_MANUAL:
            ensure_discount(data["offer_price"], data.get("regular_price"))
        data["telegram_text"] = self._telegram_text(data)
        web_ready = bool(data.get("web_ready", True)) and self._web_ready(data)
        reuse_id = data.get("deal_id")
        if self.coordinator is not None and origin == ORIGIN_MANUAL:
            if await self.coordinator.give_way_to_manual(data.get("asin")) == reuse_id:
                reuse_id = None
        reused, previous = await self._reusable(reuse_id, data.get("asin")) if reuse_id else (None, None)
        auto = origin == ORIGIN_AUTO
        if auto and reused is not None:
            data["source"] = reused.source  # el chollo sigue siendo de quien lo creó
        keep_published = reused is not None and reused.status == "active"
        if keep_published:
            web_status, scheduled_for = "active", None
        elif web_ready:
            web_status, scheduled_for = "scheduled", data["scheduled_at"]
        else:
            web_status, scheduled_for = "draft", None

        deal_data = {
            "title": data["title"],
            "slug": data.get("slug"),
            "short_description": data.get("short_description"),
            "description": data.get("description_web"),
            "image_url": data.get("image_url"),
            "images": data.get("images", []),
            "current_price": data["offer_price"],
            "previous_price": data.get("regular_price"),
            "discount_percentage": data.get("discount_percentage", 0),
            "shipping_info": data.get("shipping_info"),
            "affiliate_url": data["affiliate_url"],
            "store_id": data.get("store_id"),
            "category_id": data.get("category_id"),
            "subcategory_id": data.get("subcategory_id"),
            "brand": data.get("brand"),
            "status": web_status,
            "expires_at": data.get("expires_at"),
            "scheduled_for": scheduled_for,
            "source": data.get("source", "manual"),
            "external_id": data.get("asin"),
            "show_keepa_chart": data.get("show_keepa_chart", False),
            "telegram_text": data.get("telegram_text") or None,
        }
        auto_data = None
        if auto:
            # Sin saber qué es el precio anterior, recomendado: nunca se afirma de más.
            reference = data.get("price_reference_type") or AMAZON_LIST_PRICE
            auto_data = {"seller_id": data.get("seller_id"), "reference_type": reference}
            if data.get("returned"):
                auto_data["returned"] = True  # se comprueba con las reglas de los que vuelven
            deal_data["price_reference_type"] = reference
        if auto and reused is not None:
            # La ficha no se toca hasta que salga: los datos esperan aquí.
            deal = reused
            auto_data["deal"] = to_json({**deal_data, "created_by": reused.created_by or user_id})
            if previous is not None:
                auto_data["previous"] = snapshot(previous)
                await self.repo.delete(previous)
                previous = None
        else:
            # Con `revive_id` se actualiza ese mismo registro con los datos nuevos.
            deal = await self.deal_service.create_deal(deal_data, user_id, revive_id=reuse_id)
        fields = {
            "deal": deal,
            "deal_id": deal.id,
            "asin": data.get("asin"),
            "web_ready": web_ready,
            "title": data["title"],
            "description_web": data.get("description_web", ""),
            "telegram_text": data["telegram_text"],
            "telegram_channel_id": data.get("telegram_channel_id"),
            "offer_price": data["offer_price"],
            "regular_price": data.get("regular_price"),
            "discount_percentage": data.get("discount_percentage", 0),
            "image_url": data.get("image_url"),
            "affiliate_url": data["affiliate_url"],
            "store_name": data.get("store_name", "Amazon"),
            "category_id": data.get("category_id"),
            "scheduled_at": data["scheduled_at"],
            "origin": origin,
            "auto_data": auto_data,
            "claimed_at": None,
        }
        if previous is not None:
            # `deal_id` es único en scheduled_deals: se reutiliza la fila de la
            # programación anterior (publicada, cancelada o con error).
            for field, value in fields.items():
                setattr(previous, field, value)
            previous.status = ScheduledDealStatus.SCHEDULED
            previous.cancellation_reason = None
            return await self.repo.update(previous)
        return await self.repo.create(ScheduledDeal(**fields))

    async def get_by_deal_id(self, deal_id: str) -> ScheduledDeal:
        scheduled = await self.repo.get_by_deal_id(deal_id)
        if not scheduled:
            raise ScheduledDealNotFound(deal_id)
        return scheduled

    @classmethod
    def calculate_next_slot(
        cls, latest_scheduled_at: datetime | None, now: datetime | None = None
    ) -> datetime:
        current = cls._as_utc(now or datetime.now(timezone.utc))
        reference = current + timedelta(minutes=10)
        if latest_scheduled_at:
            reference = max(reference, cls._as_utc(latest_scheduled_at))

        local_reference = reference.astimezone(cls.PUBLICATION_TIMEZONE)
        for hour in cls.PUBLICATION_HOURS:
            candidate = datetime.combine(
                local_reference.date(), time(hour=hour), cls.PUBLICATION_TIMEZONE
            )
            if candidate > local_reference:
                return candidate.astimezone(timezone.utc)

        next_day = local_reference.date() + timedelta(days=1)
        return datetime.combine(
            next_day, time(hour=cls.PUBLICATION_HOURS.start), cls.PUBLICATION_TIMEZONE
        ).astimezone(timezone.utc)

    async def get_next_slot(self) -> datetime:
        latest = await self.repo.get_latest_pending_scheduled_at()
        return self.calculate_next_slot(latest)

    async def update(self, scheduled_id: str, changes: dict) -> ScheduledDeal:
        if self.coordinator is not None:
            await self.coordinator.lock()
        scheduled = await self.repo.get_by_id(scheduled_id)
        if not scheduled:
            raise ScheduledDealNotFound(scheduled_id)
        self._ensure_editable(scheduled)
        if getattr(scheduled, "origin", ORIGIN_MANUAL) == ORIGIN_AUTO:
            # Retocada por el dueño: pasa a ser suya y sale siempre a su hora.
            scheduled.origin = ORIGIN_MANUAL
            await apply_auto_data(self.deal_service, scheduled)

        changes = dict(changes)
        if "scheduled_at" in changes:
            changes["scheduled_at"] = self._validate_future(changes["scheduled_at"])

        candidate_scheduled_at = changes.get("scheduled_at", scheduled.scheduled_at)
        candidate_expires_at = changes.get("expires_at", scheduled.deal.expires_at)
        self._validate_before_expiry(candidate_scheduled_at, candidate_expires_at)
        ensure_discount(
            changes.get("offer_price", scheduled.offer_price), changes.get("regular_price", scheduled.regular_price)
        )

        schedule_fields = {
            "asin",
            "title",
            "description_web",
            "telegram_text",
            "telegram_channel_id",
            "offer_price",
            "regular_price",
            "discount_percentage",
            "image_url",
            "affiliate_url",
            "store_name",
            "category_id",
            "scheduled_at",
        }
        for field in schedule_fields & changes.keys():
            setattr(scheduled, field, changes[field])

        if changes.keys() & {"asin", "category_id", "affiliate_url", "offer_price", "regular_price"}:
            candidate = {
                "asin": scheduled.asin,
                "category_id": scheduled.category_id,
                "affiliate_url": scheduled.affiliate_url,
                "offer_price": scheduled.offer_price,
                "regular_price": scheduled.regular_price,
            }
            candidate.update(changes)
            scheduled.web_ready = self._web_ready(candidate)

        deal_changes = {}
        mapping = {
            "asin": "external_id",
            "title": "title",
            "description_web": "description",
            "short_description": "short_description",
            "offer_price": "current_price",
            "regular_price": "previous_price",
            "discount_percentage": "discount_percentage",
            "image_url": "image_url",
            "images": "images",
            "affiliate_url": "affiliate_url",
            "store_id": "store_id",
            "category_id": "category_id",
            "subcategory_id": "subcategory_id",
            "brand": "brand",
            "shipping_info": "shipping_info",
            "expires_at": "expires_at",
            "scheduled_at": "scheduled_for",
            "show_keepa_chart": "show_keepa_chart",
        }
        for source, target in mapping.items():
            if source in changes:
                deal_changes[target] = changes[source]
        if self._keeps_published(scheduled):
            deal_changes.pop("scheduled_for", None)
        if deal_changes:
            if not self._keeps_published(scheduled) and changes.keys() & {
                "asin", "category_id", "affiliate_url", "offer_price", "regular_price"
            }:
                deal_changes["status"] = "scheduled" if scheduled.web_ready else "draft"
                deal_changes["scheduled_for"] = candidate_scheduled_at if scheduled.web_ready else None
            await self.deal_service.update_deal(scheduled.deal_id, deal_changes)
        return await self.repo.update(scheduled)

    async def reschedule(self, scheduled_id: str, scheduled_at: datetime) -> ScheduledDeal:
        return await self.update(scheduled_id, {"scheduled_at": scheduled_at})

    async def delete(self, scheduled_id: str) -> None:
        if self.coordinator is not None:
            await self.coordinator.lock()
        scheduled = await self.repo.get_by_id(scheduled_id)
        if not scheduled:
            raise ScheduledDealNotFound(scheduled_id)
        self._ensure_editable(scheduled)
        if getattr(scheduled, "origin", ORIGIN_MANUAL) == ORIGIN_AUTO:
            await release_auto(self.repo, self.deal_service, scheduled)
            return
        if not self._keeps_published(scheduled):
            await self.deal_service.update_deal(
                scheduled.deal_id, {"status": "draft", "scheduled_for": None}
            )
        await self.repo.delete(scheduled)
