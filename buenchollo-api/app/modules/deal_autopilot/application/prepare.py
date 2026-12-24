"""Cada 5 minutos decide si toca publicar y deja preparado el siguiente chollo.

En marcha crea una programación normal del canal principal, que publica el mismo
worker que lo manual. En prueba envía el mensaje al canal Admin y nada más."""

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from app.core.channels import channel_kind
from app.core.config import Settings
from app.modules.deal_autopilot.application.copywriter import AIUnavailable, CopyWriter
from app.modules.deal_autopilot.application.discover import learn_parents, ref_of
from app.modules.deal_autopilot.application.health import check_health, record_failure
from app.modules.deal_autopilot.application.policy import PRICE_UP, RECHECK_MARGIN
from app.modules.deal_autopilot.application.returns import web_fields
from app.modules.deal_autopilot.domain.identity import ProductIndex, ProductRef, display_title
from app.modules.deal_autopilot.domain.models import (
    DISCARDED,
    MODE_LIVE,
    MODE_OFF,
    MODE_TEST,
    PUBLISHED,
    RESERVED,
    AutopilotCandidate,
    AutopilotState,
)
from app.modules.deal_autopilot.domain.returns import RETURN_TARGET, Ficha, return_rules, return_window
from app.modules.deal_autopilot.domain.rhythm import (
    MADRID,
    SEND_DELAY,
    RhythmPolicy,
    choose_interval,
    clashes_with_manual,
    goes_next,
    in_window,
    is_due,
    next_mark,
    similar_window,
)
from app.modules.deal_autopilot.domain.rules import (
    INFLATED,
    NOT_NEW,
    OWNER_REMOVED,
    REPEATED,
    SELLER_CHANGED,
    Offer,
    Rules,
    SeenPrices,
    is_new,
    offer_problems,
    reference_type,
    seller_changed,
)
from app.modules.deal_autopilot.domain.selection import MEMORY, Shown, neighbours, rank, repeats_type
from app.modules.deal_autopilot.domain.similar import Kind, product_types
from app.modules.deal_autopilot.domain.targets import BY_KEY
from app.modules.deal_autopilot.infrastructure.amazon_search import AmazonPausedError, BudgetedAmazon
from app.modules.deal_autopilot.infrastructure.repository import AutopilotRepository, QueuedCandidate
from app.modules.deals.domain.exceptions import DealNotFound, DuplicateDealError
from app.modules.deals.domain.price_reference import is_recommended
from app.modules.products.application.preview_product_from_url import ProductProviderUnavailableError
from app.modules.scheduled_deals.application.schedule_service import ScheduleService
from app.modules.scheduled_deals.domain.exceptions import DealAlreadyScheduled, InvalidSchedule
from app.modules.scheduled_deals.domain.models import ORIGIN_AUTO, ScheduledDealStatus
from app.modules.telegram.application.post_generator import TelegramPostGenerator
from app.modules.telegram.application.post_sender import send_post

logger = logging.getLogger(__name__)

# Candidatos que se comprueban en Amazon a la vez (una sola llamada).
CHECKED_AT_ONCE = 5
# Margen para que el worker vea la programación a su hora.
READY_BEFORE = timedelta(seconds=20)
DISCARDED_FOR = timedelta(hours=12)
BAD_COPY, EXISTING_DRAFT, FAILED, GONE = "textos_no_validos", "borrador_existente", "error", "no_disponible"
NOT_SENT = (ScheduledDealStatus.ERROR, ScheduledDealStatus.CANCELLED_PRICE, ScheduledDealStatus.CANCELLED_STOCK)
STORE_NAME = "Amazon"
NOTHING_GOOD, NOT_YET = "sin chollos que cumplan los filtros", "todavía no toca"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class Prepared:
    candidate: AutopilotCandidate
    offer: Offer
    copy: dict
    kind: Kind
    reference: str  # qué es el precio anterior (deals/domain/price_reference.py)
    ficha: Ficha | None = None  # la que ya tiene, si es uno que vuelve
    returned: dict | None = None  # lo que necesita su política al publicar, si es uno que vuelve


def telegram_text(offer: Offer, copy: dict, generator: TelegramPostGenerator) -> str:
    text = generator.generate_text(
        title=copy["title"],
        current_price=offer.price,
        previous_price=offer.previous_price,
        discount_pct=round(offer.discount or 0),
        description=copy["telegram"],
        affiliate_url=offer.affiliate_url,
        expires_at=offer.ends_at.astimezone(MADRID).isoformat() if offer.ends_at else None,
        price_in_image=True,
    )
    return "\n".join([text.rstrip() + "\n", *copy["tags"]]) if copy.get("tags") else text


class PrepareDeal:
    def __init__(
        self,
        repo: AutopilotRepository,
        scheduled_repo,
        schedule_service: ScheduleService,
        amazon: BudgetedAmazon,
        copywriter: CopyWriter,
        bot,
        settings: Settings,
        *,
        clock: Callable[[], datetime] = _utcnow,
    ):
        self.repo = repo
        self.scheduled_repo = scheduled_repo
        self.schedule_service = schedule_service
        self.amazon = amazon
        self.copywriter = copywriter
        self.bot = bot
        self.settings = settings
        self.clock = clock
        self.generator = TelegramPostGenerator(ai_service=_NoAI())
        self.rules = Rules.from_settings(settings)
        self.rhythm = RhythmPolicy.from_settings(settings)
        self.repeat = timedelta(days=settings.autopilot_repeat_days)
        self.return_window = return_window(self.repeat)
        self.similar = timedelta(hours=settings.autopilot_similar_hours)
        # Lo ya usado cuando se cargó la cola (aparte, para los que vuelven), y cuándo fue.
        self._taken = ProductIndex()
        self._taken_for_returned = ProductIndex()
        self._kinds: list[Kind] = []
        self._recent: list[Shown] = []
        self._looked_at = _utcnow()

    async def tick(self, now: datetime) -> str:
        state = await self.repo.state()
        if state is None or state.mode == MODE_OFF:
            return "apagado"
        live = state.mode == MODE_LIVE  # se lee ya: un rollback caduca la fila
        await self.repo.update_state(heartbeat_at=now)
        await self.repo.commit()
        try:
            result = await (self._live(state, now) if live else self._test(state, now))
        except AmazonPausedError as exc:
            await self.repo.rollback()
            result = str(exc)
        except (ProductProviderUnavailableError, AIUnavailable) as exc:
            await self.repo.rollback()
            await record_failure(self.repo, f"{'IA' if isinstance(exc, AIUnavailable) else 'Amazon'}: {exc}", now)
            result = "fallo"
        except Exception as exc:
            logger.exception("Fallo preparando la publicación automática")
            await self.repo.rollback()
            await record_failure(self.repo, f"Error inesperado ({type(exc).__name__})", now)
            result = "fallo"
        await self.repo.commit()
        if live:
            await check_health(self.repo, await self.repo.state(), now, self.rhythm)
        return result

    # ── En marcha ───────────────────────────────────────────────────────────

    async def _live(self, state: AutopilotState, now: datetime) -> str:
        await self._reconcile(now)
        slot = next_mark(now)
        if not in_window(slot, self.rhythm):
            return "fuera de horario"
        if await self.repo.has_pending_auto():
            return "ya hay una programada"
        # La cola solo se carga si toca publicar o si ha cambiado (ADR-028): cada
        # carga trae cientos de filas y esto pasa cada 5 minutos.
        last = await self.repo.last_published_at()
        if state.queue_checked_at is not None:
            if state.queue_left == 0:
                return NOTHING_GOOD
            if not is_due(slot, last, state.interval_minutes):
                return NOT_YET
            if await self._manual_near(slot):
                return "hay una manual cerca"
        queue = await self._load_queue(slot, now)
        interval = choose_interval([c.family for c in queue], state.interval_minutes, self.rhythm)
        await self.repo.update_state(interval_minutes=interval, queue_checked_at=now, queue_left=len(queue))
        await self.repo.commit()
        if not queue:
            await self.repo.clear_failure()
            return NOTHING_GOOD
        if not is_due(slot, last, interval):
            return NOT_YET
        if await self._manual_near(slot):
            return "hay una manual cerca"
        prepared = await self._choose(queue, now, slot, interval)
        if prepared is None:
            return "ninguno sigue siendo buena oferta"
        return await self._schedule(prepared, slot)

    async def _load_queue(self, slot: datetime, now: datetime) -> list[QueuedCandidate]:
        """Lo que podría salir en `slot`, igual en marcha que en prueba: sin nada ya
        usado, sin variantes y sin casi iguales. Las muestras enviadas a Admin
        cuentan como publicadas: el dueño las pasa a mano al canal principal y
        aquí no nos enteramos."""
        self._looked_at = _utcnow()  # reloj real: se compara con `updated_at`
        groups = await self.repo.ready_groups(now)
        if not groups:
            return []
        await learn_parents(self.repo, self.amazon, now, self.repeat, calls=1)
        self._taken = await self.repo.taken_products(now, self.repeat)
        if any(group.target == RETURN_TARGET for group in groups):
            self._taken_for_returned = await self.repo.taken_products(now, self.return_window, returned=True)
        self._kinds = await self._kinds_near(slot)
        recent = [(p.at, p) for p in await self.repo.recent_publications(MEMORY)]
        shown = await self.repo.tested_candidates(now - self.return_window)
        for item in shown:
            self._taken_for_returned.add(item.ref)
        shown = [item for item in shown if item.tested_at > now - self.repeat]
        for item in shown:
            self._taken.add(item.ref)
        self._kinds += [item.kind for item in shown if item.tested_at > slot - self.similar + SEND_DELAY]
        recent += [(item.tested_at, item) for item in shown]
        self._recent = [item for _, item in sorted(recent, key=lambda r: r[0], reverse=True)]
        # Lo casi igual a algo cercano ni se lee: la cola entera puede ser larga.
        blocked = [group for group in groups if self._similar_to_near(group.kind)]
        return self._distinct(await self.repo.ready_candidates(now, without=blocked))

    async def _kinds_near(self, slot: datetime) -> list[Kind]:
        """Marca y tipo de lo que sale a menos de `similar` de esa hora, antes o después."""
        if not self.similar:
            return []
        return await self.repo.kinds_around(*similar_window(slot, self.similar))

    def _similar_to_near(self, kind: Kind) -> bool:
        return bool(self.similar) and any(kind.like(near) for near in self._kinds)

    async def _manual_near(self, slot: datetime) -> bool:
        gap = self.rhythm.manual_gap
        return clashes_with_manual(slot, await self.repo.manual_times(slot - gap, slot + gap), self.rhythm)

    async def _reconcile(self, now: datetime) -> None:
        """Cierra lo reservado según cómo acabó su programación."""
        for candidate_id, status, origin in await self.repo.reserved():
            if status == ScheduledDealStatus.SCHEDULED and origin == ORIGIN_AUTO:
                continue
            if status == ScheduledDealStatus.PUBLISHED:
                values = {"status": PUBLISHED}
                await self.repo.clear_failure(sent=True)
            elif status in NOT_SENT:  # también si el dueño la hizo suya y no salió
                values = {"status": DISCARDED, "discard_reason": FAILED}
            else:  # borrada, cancelada a mano o hecha suya por el dueño
                values = {"status": DISCARDED, "discard_reason": OWNER_REMOVED}
            await self.repo.update_candidate(candidate_id, not_before=now + self.repeat, **values)
        await self.repo.commit()

    @staticmethod
    def _ref(candidate: AutopilotCandidate) -> ProductRef:
        return ProductRef(candidate.asin, candidate.parent_asin, tuple(candidate.title_keys))

    def _distinct(self, candidates: list[QueuedCandidate]) -> list[QueuedCandidate]:
        """Un candidato por producto y por marca y tipo (el mejor puntuado), y
        ninguno ya usado ni casi igual a algo cercano."""
        result, seen, kinds = [], ProductIndex(), list(self._kinds)
        for candidate in candidates:
            taken = self._taken_for_returned if candidate.deal_id else self._taken
            if candidate.ref in taken or candidate.ref in seen:
                continue
            if self.similar and any(candidate.kind.like(kind) for kind in kinds):
                continue
            seen.add(candidate.ref)
            kinds.append(candidate.kind)
            result.append(candidate)
        return result

    async def _choose(
        self, queue: list[QueuedCandidate], now: datetime, slot: datetime, interval: int
    ) -> Prepared | None:
        """El mejor que siga siendo buena oferta ahora mismo, con sus textos."""
        manual = await self.repo.next_manual(slot)
        following = manual if manual and goes_next(manual.at, slot, interval, self.rhythm) else None
        near = neighbours(self._recent, following)
        best = rank(queue, self._recent, following)[:CHECKED_AT_ONCE]
        offers = await self.amazon.offers([c.asin for c in best], now)
        today = now.astimezone(MADRID).date()
        seen = await self.repo.seen_prices(offers, today)
        nodes = await self.repo.categories()
        fallback: Prepared | None = None
        for item in best:
            if fallback and repeats_type(item.kind, near) >= repeats_type(fallback.kind, near):
                break  # este y los que siguen repiten lo mismo que el que ya está listo
            offer, ficha = offers.get(item.asin), None
            if item.deal_id:
                ficha = await self.repo.ficha(item.deal_id)
                if ficha is None:
                    continue  # el dueño la acaba de terminar: deja de estar en la cola
                offer = offer and ficha.applied_to(offer)
            problems = [GONE] if offer is None else self._problems(item, offer, now, seen.get(item.asin))
            if INFLATED in problems:
                await self.repo.record_seen(offer, problems, today)  # para el recuento del panel
            if problems:
                await self._discard(item.id, problems[0], now + DISCARDED_FOR)
                continue
            candidate = await self.repo.candidate(item.id)
            title = ficha.title if ficha else display_title(candidate.raw_title)
            copy = candidate.copy
            if copy is None or "telegram" not in copy:
                copy = await self.copywriter.write(offer, title, None if ficha else BY_KEY[candidate.target], nodes)
                if copy is None:
                    await self._discard(item.id, BAD_COPY, now + self.repeat)
                    continue
                if ficha:
                    copy |= {"category_id": ficha.category_id, "subcategory_id": ficha.subcategory_id}
                await self.repo.update_candidate(item.id, copy=copy)
                await self.repo.commit()  # si no da tiempo ahora, ya estará hecho
            await self.repo.commit()
            copy, returned = {**copy, "title": title}, None
            if ficha:
                returned = {"max_price": item.max_price, "short": copy["short"], "long": copy["long"]}
                web = web_fields(ficha, short=copy["short"], long=copy["long"])
                copy |= {"short": web["short_description"], "long": web["description"],
                         "category_id": ficha.category_id, "subcategory_id": ficha.subcategory_id}
            # Los textos pueden haberle dado una categoría distinta de la buscada.
            slug = next((node.slug for node in nodes if node.id == copy["subcategory_id"]), None)
            kind = Kind(candidate.brand, product_types(slug, candidate.target))
            if self._similar_to_near(kind):
                continue
            prepared = Prepared(
                candidate, offer, copy, kind, reference_type(offer, seen.get(item.asin)), ficha, returned
            )
            # Con esa categoría repite tipo con lo de al lado y puede haber otro que no.
            # Si al final no lo hay, sale este: no se pierde el hueco.
            if repeats_type(kind, near) > repeats_type(item.kind, near) and any(
                repeats_type(other.kind, near) < repeats_type(kind, near) for other in queue if other is not item
            ):
                fallback = fallback or prepared
                continue
            return prepared
        await self.repo.commit()
        return fallback

    def _problems(self, item: QueuedCandidate, offer: Offer, now: datetime, seen: SeenPrices | None) -> list[str]:
        """Por qué ya no puede salir. Los que vuelven no han pasado por el buscador: no
        se sabe quién los vendía, así que basta con que lo diga ahora."""
        returned = item.deal_id is not None
        problems = offer_problems(offer, return_rules(self.rules) if returned else self.rules, None, now, seen)
        if seller_changed(offer.seller_id if returned else item.seller_id, offer.seller_id):
            problems.append(SELLER_CHANGED)
        if returned and not is_new(offer):
            problems.append(NOT_NEW)
        if returned and offer.price and offer.price > item.max_price:
            problems.append(PRICE_UP)
        return problems

    async def _discard(self, candidate_id: str, reason: str, until: datetime) -> None:
        logger.info("Candidato %s descartado: %s", candidate_id, reason)
        await self.repo.update_candidate(candidate_id, status=DISCARDED, discard_reason=reason, not_before=until)

    async def _schedule(self, prepared: Prepared, slot: datetime) -> str:
        if self.clock() > slot - READY_BEFORE:
            return "preparado para el siguiente hueco"
        candidate, offer, copy, ficha = prepared.candidate, prepared.offer, prepared.copy, prepared.ficha
        # Los que vuelven no traen el padre, y hace falta para reconocer una variante al publicar.
        candidate_id, parent_asin = candidate.id, offer.parent_asin or candidate.parent_asin
        # Con el turno de programaciones cogido: ni otra pasada ni el panel pueden
        # colarse entre estas comprobaciones y el alta.
        await self.scheduled_repo.lock_schedule()
        now = self.clock()
        if await self.repo.mode() != MODE_LIVE:
            return "modo cambiado"
        if await self.repo.has_pending_auto() or await self._manual_near(slot):
            return "se ha adelantado otra"
        taken_before = self._taken_for_returned if ficha else self._taken
        changed = await self.repo.taken_products(
            now, self.return_window if ficha else self.repeat, changed_since=self._looked_at - RECHECK_MARGIN,
            returned=ficha is not None,
        )
        refs = (ref_of(offer), self._ref(candidate))
        if any(ref in taken for ref in refs for taken in (taken_before, changed)):
            await self._discard(candidate.id, REPEATED, now + self.repeat)
            return "ya programado o publicado"
        if any(prepared.kind.like(kind) for kind in await self._kinds_near(slot)):
            return "casi igual a otro reciente"
        store = await self.repo.amazon_store()
        try:
            scheduled = await self.schedule_service.create(
                {
                    "asin": offer.asin,
                    "title": copy["title"],
                    "description_web": copy["long"],
                    "short_description": copy["short"],
                    "telegram_text": telegram_text(offer, copy, self.generator),
                    "telegram_channel_id": self.settings.telegram_main_channel_id,
                    "offer_price": offer.price,
                    "regular_price": offer.previous_price,
                    "price_reference_type": prepared.reference,
                    "discount_percentage": round(offer.discount or 0),
                    "image_url": offer.image_url,
                    "images": list(offer.images)[:20],
                    "affiliate_url": offer.affiliate_url,
                    "store_id": store[0] if store else None,
                    "store_name": store[1] if store else STORE_NAME,
                    "category_id": copy["category_id"],
                    "subcategory_id": copy["subcategory_id"],
                    "brand": offer.brand,
                    "shipping_info": ficha.shipping_info if ficha else "Gestionado por Amazon",
                    # La fecha de Amazon no se queda en la ficha del dueño: caducada por fecha no volvería nunca.
                    "expires_at": ficha.expires_at if ficha else offer.ends_at,
                    "scheduled_at": slot,
                    "source": "auto",
                    "seller_id": offer.seller_id,
                    "show_keepa_chart": ficha.show_keepa_chart if ficha else True,
                    "deal_id": candidate.deal_id if ficha else await self.repo.reusable_deal_id(offer.asin),
                    "returned": prepared.returned,
                },
                author_id(self.settings),
                origin=ORIGIN_AUTO,
            )
        except (DuplicateDealError, DealAlreadyScheduled, DealNotFound, InvalidSchedule) as exc:
            await self.repo.rollback()
            logger.info("Candidato %s no programable: %s", offer.asin, exc)
            await self._discard(candidate_id, EXISTING_DRAFT, now + self.repeat)
            return "ya existe en el panel"
        await self.repo.update_candidate(
            candidate_id, status=RESERVED, scheduled_deal_id=scheduled.id, parent_asin=parent_asin
        )
        await self.repo.clear_failure()
        await self.repo.commit()
        return f"programado {offer.asin} para las {slot.astimezone(MADRID):%H:%M}"

    # ── Prueba ──────────────────────────────────────────────────────────────

    async def _test(self, state: AutopilotState, now: datetime) -> str:
        """Solo un mensaje a Admin: ni chollo, ni programación, ni web, ni redes."""
        limit, every = self.settings.autopilot_test_max_posts, self.settings.autopilot_test_interval_minutes
        if channel_kind(self.settings.telegram_admin_channel_id, self.settings) != "admin":
            await record_failure(self.repo, "Modo prueba sin un canal Admin distinto del principal", now)
            return "sin canal Admin"
        if state.test_sent >= limit:
            return "pruebas de esta activación completadas"
        if not in_window(now, self.rhythm):
            return "fuera de horario"
        if state.last_test_at is not None and now - state.last_test_at < timedelta(minutes=every) - SEND_DELAY:
            return "todavía no toca"
        queue = await self._load_queue(now, now)
        prepared = await self._choose(queue, now, now, every) if queue else None
        if prepared is None:
            return NOTHING_GOOD
        if await self.repo.mode() != MODE_TEST:
            return "modo cambiado"
        # Se cuenta antes de enviar: un reinicio no puede repetir la prueba.
        await self.repo.update_state(test_sent=state.test_sent + 1, last_test_at=now)
        await self.repo.update_candidate(prepared.candidate.id, tested_at=now)
        await self.repo.commit()
        admin = self.settings.telegram_admin_channel_id
        if state.test_sent == 0:
            await asyncio.to_thread(self.bot.send_admin_notification, (
                f"🧪 Modo prueba activado: aquí llegarán hasta {limit} chollos, uno cada {every} minutos, tal y como "
                "saldrían en el canal. No se publican en ningún otro sitio."
            ), chat_id=admin)
        offer = prepared.offer
        sent = await send_post(
            self.bot,
            self.generator,
            text=telegram_text(offer, prepared.copy, self.generator),
            image_url=offer.image_url,
            current_price=offer.price,
            previous_price=offer.previous_price,
            discount=round(offer.discount or 0),
            store=STORE_NAME,
            chat_id=admin,
            recommended=is_recommended(prepared.reference),
            automatic=True,
        )
        if sent is None:
            # Seguro que no llegó (en la duda se da por enviada): no cuenta como
            # publicada y puede salir más tarde.
            await self.repo.update_candidate(prepared.candidate.id, tested_at=None)
            await self._discard(prepared.candidate.id, FAILED, now + DISCARDED_FOR)
            await record_failure(self.repo, "Telegram no aceptó la prueba", now, sending=True)
            return "prueba no enviada"
        await self.repo.update_candidate(
            prepared.candidate.id, test_message_id=getattr(self.bot, "last_message_id", None)
        )
        await self.repo.clear_failure(sent=True)
        return f"prueba enviada ({offer.asin})"


class _NoAI:
    """El generador solo da formato: los textos ya vienen escritos."""


def author_id(settings: Settings) -> str:
    return (settings.autopilot_author_id or settings.blog_autopublish_author_id or "").strip()


async def _run(settings: Settings) -> None:
    from app.core.jobs import job_session
    from app.modules.deal_autopilot.application.factory import build_prepare

    async with job_session(settings) as session:
        try:
            result = await build_prepare(session, settings).tick(_utcnow())
            if result != "apagado":
                logger.info("Publicación automática: %s", result)
        except Exception:
            await session.rollback()
            logger.exception("Fallo global de la publicación automática")


def run_autopilot_prepare(settings: Settings) -> None:
    if settings.database_url:
        asyncio.run(_run(settings))
