import asyncio
import logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from collections.abc import Callable
from functools import partial
from typing import Protocol

from sqlalchemy.exc import SQLAlchemyError

from app.core import events
from app.core.channels import whatsapp_publishes
from app.core.config import Settings
from app.core.discount import DiscountTooLow, ensure_discount, shown_discount
from app.core.jobs import job_session
from app.modules.catalog.domain.parked_drafts import LOW_DISCOUNT
from app.modules.deals.domain.price_reference import AMAZON_LIST_PRICE, has_recommended_price, is_recommended
from app.modules.deals.infrastructure.repository import DealRepository
from app.modules.telegram.application.publications import PublicationRecorder
from app.modules.telegram.domain.exceptions import (
    TelegramAlreadyPublished, TelegramPublicationConflict, TelegramPublicationInProgress, TelegramUnresolvedDoubt,
)
from app.modules.telegram.domain.models import RELAY_OPEN, RELAY_SENT
from app.modules.telegram.infrastructure.doubt_repository import TelegramDoubtRepository
from app.modules.telegram.infrastructure.publication_repository import TelegramPublicationRepository
from app.modules.products.application.preview_product_from_url import ProductProviderBusyError
from app.modules.products.domain.entities import ProductPreview
from app.modules.products.infrastructure.amazon_client import AmazonProductClient, extract_asin_from_url, is_amazon_url
from app.modules.scheduled_deals.application.repricing import PriceInTitle, Quote, telegram_text, title_text, web_text
from app.modules.scheduled_deals.domain.models import ORIGIN_AUTO, ScheduledDeal, ScheduledDealStatus
from app.modules.scheduled_deals.infrastructure.repository import ScheduledDealRepository
from app.modules.telegram.application.deal_photo import store_name_of
from app.modules.telegram.application.delivery import in_doubt
from app.modules.telegram.application.doubts import record_doubt
from app.modules.telegram.application.main_channel import (
    MainChannelPublisher, build_main_channel_publisher, content_of,
)
from app.modules.telegram.application.post_generator import TelegramPostGenerator
from app.modules.telegram.application.post_sender import ReadyPost, deliver_post, prepare_post
from app.modules.telegram.application.whatsapp_copy import send_whatsapp_copy
from app.modules.telegram.application.whatsapp_formatter import to_whatsapp_text
from app.modules.telegram.infrastructure.telegram_bot import TelegramBot

logger = logging.getLogger(__name__)

# Un envío real no dura tanto (deal_photo.py limita sus plazos): si la reserva
# sigue abierta pasado este tiempo, el proceso cayó a mitad.
UNCONFIRMED_AFTER = timedelta(minutes=10)
SAVE_FAILED = "Salió en Telegram, pero falló al guardarla: puede faltar en otras redes"
UNCONFIRMED = "No consta que saliera en Telegram. Míralo en el canal antes de repetirlo"
CHECKING = "Comprobando si salió en Telegram. No lo repitas todavía"
ALREADY_PUBLISHED = "El chollo acababa de salir en el canal principal"
EXPIRED = "El chollo caducó antes de publicarse"
UNCLOSABLE = "A mitad de envío y no se puede cerrar: revisar a mano"
# Lo que se quita de un texto porque ya no es verdad. Se ve en el panel, en la programación.
REMOVED = "Ha cambiado el precio y se ha quitado del texto: "
# Cuánto se espera a que Amazon vuelva a responder antes de dar error.
AMAZON_RETRY_WINDOW = timedelta(minutes=30)
# Cómo acabó un envío que la BD no dejó anotar: programación → (`claimed_at` de ese
# intento, por qué no salió o None si salió). Vive en el proceso del scheduler; si
# se pierde, la reserva se cierra como un envío que no se sabe si salió.
_outcomes: dict[str, tuple[datetime, Exception | None]] = {}


class UnknownProduct(ProductProviderBusyError):
    """El enlace es de Amazon, pero no se sabe de qué producto: puede ser un corte."""

    def __init__(self) -> None:
        super().__init__("No se puede comprobar el precio: no se sabe qué producto de Amazon es el del enlace")


# Quedan en el panel y en el registro, sin mensaje a Admin (decisión del dueño, ADR-034).
_QUIET = (UnknownProduct, PriceInTitle)


def _is_auto(scheduled) -> bool:
    return getattr(scheduled, "origin", None) == ORIGIN_AUTO


def _recommended(scheduled) -> bool:
    """¿El precio anterior es solo el recomendado? El de una automática espera en
    `auto_data` hasta que sale; en lo manual, solo si la ficha viene de una."""
    if _is_auto(scheduled):
        return is_recommended((scheduled.auto_data or {}).get("reference_type") or AMAZON_LIST_PRICE)
    return has_recommended_price(getattr(scheduled, "deal", None))


class ProductVerifier(Protocol):
    def get_product_preview(self, asin: str) -> ProductPreview | None: ...


class AutoDealPolicy(Protocol):
    """Reglas de las programaciones automáticas; las pone `deal_autopilot`.
    Los motivos que devuelven son para el registro; None = adelante."""

    async def before_check(self, scheduled: ScheduledDeal, now: datetime) -> str | None: ...
    async def amazon_failed(self, exc: Exception, now: datetime) -> None: ...
    def rejects(self, scheduled: ScheduledDeal, product: ProductPreview | None, now: datetime) -> str | None: ...
    async def conflict(self, scheduled: ScheduledDeal, now: datetime) -> str | None: ...
    def doubts_since(self, scheduled: ScheduledDeal) -> datetime | None:
        """Desde cuándo una entrega dudosa del mismo producto impide publicarlo; None: siempre."""
        ...
    async def publishing(self, scheduled: ScheduledDeal) -> None: ...
    async def released(self, scheduled: ScheduledDeal, reason: str, now: datetime) -> None: ...


class PublicationBot(Protocol):
    def send_preformatted(
        self, text: str, entities: list[dict], image_url: str | None = None,
        chat_id: str | None = None,
    ) -> bool: ...

    def send_admin_notification(self, text: str, chat_id: str | None = None) -> bool: ...

    # Tarjeta de oferta (deal_photo.py). Un bot sin ellas publica la foto original.
    def download_image(self, url: str, deadline: float | None = None) -> bytes | None: ...

    def send_photo_bytes(
        self, content: bytes, chat_id: str | None = None, caption: str = "",
        entities: list[dict] | None = None, deadline: float | None = None,
    ) -> bool: ...


class ScheduledPublicationWorker:
    def __init__(
        self,
        session,
        repo: ScheduledDealRepository,
        product_verifier: ProductVerifier,
        bot: PublicationBot,
        main_channel_id: str,
        admin_chat_id: str,
        publications=None,
        whatsapp_auto: Callable[[str], bool] | None = None,
        auto_policy: AutoDealPolicy | None = None,
        main_channel: MainChannelPublisher | None = None,
    ):
        self.session = session
        self.repo = repo
        self.product_verifier = product_verifier
        self.bot = bot
        self.main_channel_id = main_channel_id
        self.admin_chat_id = admin_chat_id
        self.generator = TelegramPostGenerator()
        self.auto_policy = auto_policy
        # Canal principal con el mensajero (iconos animados). None → siempre el bot.
        self.main_channel = main_channel
        # Registro de lo enviado (telegram_publications); opcional en tests.
        self.publications = publications
        # Si un canal de Telegram sale solo en el Canal de WhatsApp (entonces la
        # copia «versión WhatsApp» al canal Admin sobra). None → nunca.
        self.whatsapp_auto = whatsapp_auto or (lambda channel_id: False)
        # Tarjeta de oferta y texto del último post enviado (los reutilizan el
        # registro y la copia de WhatsApp).
        self._card: bytes | None = None
        self._sent_text: str | None = None
        # Reserva hecha para la programación en curso y si el envío pudo llegar a salir.
        self._claimed_at: datetime | None = None
        self._maybe_sent = False
        self._in_doubt = False
        # Los datos con los que se programó la que está en curso (`_recalculated`).
        self._start: tuple | None = None

    async def process_due(self, now: datetime | None = None) -> int:
        """Una transacción por programación (como en scheduled_tasks, finding 8):
        lo ya publicado en Telegram queda confirmado aunque la BD falle en una
        programación posterior.

        Cada una se bloquea con FOR UPDATE SKIP LOCKED en su propia transacción,
        de modo que el commit de una no libera el bloqueo de las demás."""
        current_time = now or datetime.now(timezone.utc)
        await self._close_unconfirmed(current_time)
        pending_ids = await self.repo.get_pending_ids_until(current_time + timedelta(minutes=5))
        processed = 0
        for scheduled_id in pending_ids:
            self._sent_text, self._claimed_at, self._maybe_sent, self._in_doubt = None, None, False, False
            self._start = None
            try:
                scheduled = await self.repo.lock_pending(scheduled_id)
                if scheduled is not None:
                    processed += 1
                    await self._process_or_mark_error(scheduled, current_time)
                await self.session.commit()
            except Exception as exc:
                logger.exception("Error de BD procesando la programacion %s", scheduled_id)
                self._remember_outcome(scheduled_id, exc)
                await self.session.rollback()
        return processed

    async def _close_unconfirmed(self, now: datetime) -> None:
        """Reservadas para enviar y sin cerrar: el proceso cayó a mitad o el envío
        quedó en duda. NO se reenvían: antes una publicación de menos que dos
        iguales. Una del dueño solo cuenta como publicada si consta que salió.

        Una transacción por fila: la que no se pueda cerrar no frena a las demás."""
        for scheduled_id in await self.repo.get_unconfirmed_ids(now - UNCONFIRMED_AFTER):
            try:
                await self._close_one_unconfirmed(scheduled_id, now)
            except Exception:
                logger.exception("No se pudo cerrar la programación sin confirmar %s", scheduled_id)
                await self.session.rollback()
                await self._report_unclosable(scheduled_id)

    async def _close_one_unconfirmed(self, scheduled_id: str, now: datetime) -> None:
        scheduled = await self.repo.lock_unconfirmed(scheduled_id)
        if scheduled is None:
            await self.session.commit()
            return
        await self._close_claimed(scheduled, now)

    async def _close_claimed(self, scheduled: ScheduledDeal, now: datetime) -> None:
        """Cierra una reserva según lo que conste: salió, no salió o no se sabe. Lo
        último lo decide el registro de envíos (ADR-031), que es quien avisa."""
        scheduled_id = scheduled.id
        self._start = self._saved_start(scheduled)
        claimed_at, unsent_because = _outcomes.get(scheduled_id, (None, None))
        known = claimed_at is not None and claimed_at == scheduled.claimed_at
        if known and unsent_because is not None:
            await self._close_unsent(scheduled, unsent_because, now)
            _outcomes.pop(scheduled_id, None)
            return
        doubts = TelegramDoubtRepository(self.session)
        if known:
            await doubts.confirm_sent(self._relay_of(scheduled)["key"])
            state = RELAY_SENT
        else:
            # En la misma transacción: no se puede cerrar sin que alguien vaya a saberlo.
            state = await doubts.close_interrupted(channel_id=self._channel_of(scheduled), **self._relay_of(scheduled))
        if state in RELAY_OPEN:
            await self.session.commit()  # aún puede saberse
            return
        logger.error("Programación %s sin cerrar (%s): no se reenvía", scheduled.id, state)
        if _is_auto(scheduled) and self.auto_policy is not None:
            await self.auto_policy.publishing(scheduled)
        self._update_deal(scheduled, scheduled.claimed_at)
        sent = state == RELAY_SENT
        scheduled.status = (
            ScheduledDealStatus.PUBLISHED if sent or _is_auto(scheduled) else ScheduledDealStatus.ERROR
        )
        # Una en duda ya se anunció a las demás redes al enviarla (`_finish`); el resto, no.
        announced = scheduled.cancellation_reason == CHECKING
        unannounced = sent and not announced
        scheduled.cancellation_reason = SAVE_FAILED if unannounced else None if sent else UNCONFIRMED
        await self.repo.update(scheduled)
        if not announced:
            await self._announce_on_web(scheduled, self._channel_of(scheduled))
        await self.session.commit()
        _outcomes.pop(scheduled_id, None)
        if unannounced and not _is_auto(scheduled):
            self._notify_admin(f"⚠️ {scheduled.title}: {SAVE_FAILED}. No la repitas.")

    async def _close_unsent(self, scheduled: ScheduledDeal, reason: Exception, now: datetime) -> None:
        """Consta que no salió, y por qué."""
        if _is_auto(scheduled) and self.auto_policy is not None:
            scheduled.claimed_at = None
            conflict = isinstance(reason, TelegramPublicationConflict)
            await self._release_auto(scheduled, "ya_en_el_canal" if conflict else "telegram", now)
        elif isinstance(reason, TelegramPublicationInProgress):
            # Se vuelve a mirar en el siguiente paso.
            logger.info("Programación %s: el mismo chollo se está publicando ahora", scheduled.id)
            scheduled.claimed_at = None
            if self._start is not None:  # el límite de subida se mide siempre contra el precio de partida
                self._restore_start(scheduled)
            await self.repo.update(scheduled)
        elif isinstance(reason, TelegramUnresolvedDoubt):
            # El aviso ya está pedido, y decide el dueño.
            logger.warning("Programación %s: un envío anterior del mismo chollo quedó en duda", scheduled.id)
            scheduled.status = ScheduledDealStatus.ERROR
            scheduled.cancellation_reason = str(reason)
            await self.repo.update(scheduled)
        elif isinstance(reason, TelegramAlreadyPublished):
            await self._close_already_published(scheduled, now)
        else:
            await self._save_error(scheduled, reason)
            return
        await self.session.commit()

    async def _close_already_published(self, scheduled: ScheduledDeal, now: datetime) -> None:
        """El mismo chollo acaba de salir por otro lado: ni error, ni repetirlo, ni más redes."""
        logger.info("Programación %s: su chollo ya había salido en el canal principal", scheduled.id)
        self._update_deal(scheduled, now)
        scheduled.status = ScheduledDealStatus.PUBLISHED
        scheduled.cancellation_reason = ALREADY_PUBLISHED
        await self.repo.update(scheduled)
        await self._announce_on_web(scheduled, self._channel_of(scheduled))

    def _remember_outcome(self, scheduled_id: str, exc: Exception) -> None:
        """Antes de tocar la BD: si no deja guardarlo, al cerrar la reserva aún se
        sabrá si salió. Del envío en duda no se apunta nada."""
        if self._claimed_at is None or _outcomes.get(scheduled_id, (None,))[0] == self._claimed_at:
            return
        if not self._maybe_sent:
            _outcomes[scheduled_id] = (self._claimed_at, exc)
        elif self._sent_text is not None and not self._in_doubt:
            _outcomes[scheduled_id] = (self._claimed_at, None)

    def _channel_of(self, scheduled: ScheduledDeal) -> str:
        return scheduled.telegram_channel_id or self.main_channel_id

    @staticmethod
    def _relay_of(scheduled: ScheduledDeal) -> dict:
        """La reserva ya impide repetir una programación: cada una es un intento nuevo."""
        return {
            "key": f"s-{scheduled.id}-{int(scheduled.claimed_at.timestamp() * 1000)}", "title": scheduled.title,
            "source": "auto" if _is_auto(scheduled) else "scheduled",
            "content": content_of(getattr(scheduled, "deal_id", None), scheduled.telegram_text, scheduled.asin),
        }

    async def _report_unclosable(self, scheduled_id: str) -> None:
        """Un solo aviso por programación: el motivo guardado dice que ya se dio."""
        try:
            scheduled = await self.repo.lock_unconfirmed(scheduled_id)
            pending = scheduled is not None and scheduled.cancellation_reason != UNCLOSABLE
            if pending:
                scheduled.cancellation_reason = UNCLOSABLE
                await self.repo.update(scheduled)
            await self.session.commit()
            if pending:
                self._notify_admin(
                    f"⚠️ {scheduled.title} se quedó a mitad de envío y no se puede cerrar. No se reenvía: comprueba si "
                    "salió en Telegram y revisa su ficha."
                )
        except Exception:
            logger.exception("Error de BD avisando de la programación %s", scheduled_id)
            await self.session.rollback()

    async def _claim(self, scheduled: ScheduledDeal, now: datetime) -> ScheduledDeal | None:
        """Reserva la programación y la confirma en BD antes de enviar nada. A
        partir de aquí ningún reinicio ni fallo de BD puede repetir el envío.

        Se llama con el post ya preparado: una caída antes de este punto deja la
        programación pendiente y sale en el siguiente paso.

        None si mientras tanto la han movido, borrado, editado o reservado, o si
        algo manual tiene preferencia sobre una automática."""
        # Lo recalculado se guarda con la reserva, no antes: si no se reserva, el siguiente
        # intento parte otra vez de lo que programó el dueño.
        updated = self._recalculated(scheduled)
        if self._start is not None:
            self._restore_start(scheduled)
        auto, prepared_from = _is_auto(scheduled), self._sent_fields(scheduled)
        await self.session.commit()  # suelta la fila: primero el turno, después la fila
        await self.repo.lock_schedule()
        fresh = await self.repo.lock_pending(scheduled.id)
        if fresh is None or fresh.scheduled_at > now or _is_auto(fresh) != auto:
            return None
        if self._sent_fields(fresh) != prepared_from:
            logger.info("Programación %s editada al ir a enviarla: sale en el siguiente paso", fresh.id)
            return None
        if auto:
            reason = await self.auto_policy.conflict(fresh, now)
            if reason:
                await self._release_auto(fresh, reason, now)
                return None
        if self._start is not None:
            self._set_recalculated(fresh, updated)
            title, text, price, discount, reason = self._start
            # Si el proceso cae al enviar, quien la cierre sabrá de qué precio partía.
            fresh.auto_data = {"start": [title, text, str(price), discount, reason]}
        elif not auto:
            fresh.auto_data = None  # el de una reserva anterior ya no vale
        fresh.claimed_at = self._claimed_at = datetime.now(timezone.utc)
        await self.repo.update(fresh)
        await self.session.commit()
        return fresh

    @staticmethod
    def _recalculated(scheduled: ScheduledDeal) -> tuple:
        """Lo que cambia `_update_price`."""
        return (scheduled.title, scheduled.telegram_text, scheduled.offer_price, scheduled.discount_percentage,
                scheduled.cancellation_reason)

    @staticmethod
    def _set_recalculated(scheduled: ScheduledDeal, values: tuple) -> None:
        (scheduled.title, scheduled.telegram_text, scheduled.offer_price, scheduled.discount_percentage,
         scheduled.cancellation_reason) = values

    @staticmethod
    def _saved_start(scheduled: ScheduledDeal) -> tuple | None:
        saved = None if _is_auto(scheduled) else (getattr(scheduled, "auto_data", None) or {}).get("start")
        if not saved:
            return None
        title, text, price, discount, reason = saved
        return title, text, Decimal(price), discount, reason

    def _restore_start(self, scheduled: ScheduledDeal) -> None:
        self._set_recalculated(scheduled, self._start)

    @staticmethod
    def _sent_fields(scheduled: ScheduledDeal) -> tuple:
        """Lo que ya está dentro del post preparado."""
        return (scheduled.title, scheduled.telegram_text, scheduled.image_url, scheduled.offer_price, scheduled.regular_price,
                scheduled.discount_percentage, scheduled.telegram_channel_id)

    async def _release_auto(self, scheduled: ScheduledDeal, reason: str, now: datetime) -> None:
        """Una automática que no sale no deja rastro ni avisa: vuelve a su cola
        o se descarta, según el motivo."""
        logger.info("Automática %s retirada: %s", scheduled.id, reason)
        await self.auto_policy.released(scheduled, reason, now)

    async def _process_or_mark_error(self, scheduled: ScheduledDeal, now: datetime) -> None:
        scheduled_id = scheduled.id  # si falla la BD, el objeto caduca y ya no se puede leer
        if _is_auto(scheduled):
            # Un fallo inesperado deshace lo no confirmado: si no llegó a
            # reservarse se reintenta; si ya se estaba enviando, no se repite.
            await self._process_auto(scheduled, now)
            return
        try:
            await self._process_one(scheduled, now)
        except ProductProviderBusyError as exc:
            if now - scheduled.scheduled_at < AMAZON_RETRY_WINDOW:
                # Pasajero (429, 5xx, red): sigue pendiente y se reintenta en 5 min.
                logger.warning("Amazon no responde para %s (%s); se reintenta", scheduled.id, exc)
                return
            await self._mark_error(scheduled_id, exc, now)
        except Exception as exc:
            await self._mark_error(scheduled_id, exc, now)

    async def _mark_error(self, scheduled_id: str, exc: Exception, now: datetime) -> None:
        """Si lo que falló es la BD, la sesión solo vuelve a servir tras un rollback;
        por eso la fila se vuelve a leer. Si esto también falla, queda como estaba:
        pendiente si no se había reservado o, si no, a la espera de `_close_unconfirmed`."""
        if not isinstance(exc, TelegramPublicationConflict):
            logger.error("Error publicando programacion %s", scheduled_id, exc_info=exc)
        self._remember_outcome(scheduled_id, exc)
        await self.session.rollback()
        if self._claimed_at is not None:
            scheduled = await self.repo.lock_unconfirmed(scheduled_id)
            if scheduled is not None:
                if scheduled.claimed_at == self._claimed_at:  # si no, la está enviando otro proceso
                    await self._close_claimed(scheduled, now)
                return
        scheduled = await self.repo.lock_pending(scheduled_id)
        if scheduled is not None:
            await self._save_error(scheduled, exc)

    async def _save_error(self, scheduled: ScheduledDeal, exc: Exception) -> None:
        # El detalle de un fallo de BD lleva la consulta y sus datos: solo en el log.
        detail = "Fallo de la base de datos" if isinstance(exc, SQLAlchemyError) else str(exc) or type(exc).__name__
        scheduled.status = ScheduledDealStatus.ERROR
        scheduled.cancellation_reason = detail[:500]
        await self.repo.update(scheduled)
        await self.session.commit()
        if not isinstance(exc, _QUIET):
            self._notify_admin(f"⚠️ Error al publicar automáticamente: {scheduled.title}. {detail[:250]}")

    async def _process_auto(self, scheduled: ScheduledDeal, now: datetime) -> None:
        """Programación del publicador automático (ADR-029). Se comprueba una sola
        vez, a su hora, y ante cualquier duda no sale."""
        if scheduled.scheduled_at > now:
            return
        if self.auto_policy is None:
            logger.error("Programación automática %s sin reglas para publicarla", scheduled.id)
            return
        reason = await self.auto_policy.before_check(scheduled, now)
        if reason:
            await self._release_auto(scheduled, reason, now)
            return
        try:
            product = await asyncio.to_thread(self.product_verifier.get_product_preview, scheduled.asin)
        except Exception as exc:
            await self.auto_policy.amazon_failed(exc, now)
            await self._release_auto(scheduled, "amazon", now)
            return
        reason = self.auto_policy.rejects(scheduled, product, now)
        if reason:
            await self._release_auto(scheduled, reason, now)
            return
        price = Decimal(str(product.current_price)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        # El texto no lleva el precio (va en la tarjeta), así que sigue valiendo.
        scheduled.offer_price = price
        scheduled.discount_percentage = self._discount(price, scheduled.regular_price)
        post = await self._prepare_post(scheduled)
        if post.card is None:
            await self._release_auto(scheduled, "tarjeta", now)
            return
        claimed = await self._claim(scheduled, now)
        if claimed is None:
            return
        try:
            problem = None if await self._deliver(claimed, post, self.main_channel_id) else "telegram"
        except TelegramPublicationConflict as exc:
            problem = "ya_en_el_canal"  # o puede que esté: se sigue con otro producto
            self._remember_outcome(claimed.id, exc)
        if problem:
            claimed.claimed_at = None
            await self._release_auto(claimed, problem, now)
            return
        await self.auto_policy.publishing(claimed)
        await self._mark_published(claimed, self.main_channel_id, now, product)

    async def _process_one(self, scheduled: ScheduledDeal, now: datetime) -> None:
        if await self._reject_expired(scheduled, now):
            return
        if not scheduled.asin and is_amazon_url(scheduled.affiliate_url):
            scheduled.asin = await asyncio.to_thread(extract_asin_from_url, scheduled.affiliate_url)
            if not scheduled.asin:
                raise UnknownProduct()
        # Otras tiendas: no hay dónde consultar el precio y sale el que escribió el dueño (ADR-034).
        if not scheduled.asin:
            if await self._reject_low_discount(scheduled, scheduled.offer_price) or scheduled.scheduled_at > now:
                return
            await self._send(scheduled, now)
            return

        product = self.product_verifier.get_product_preview(scheduled.asin)
        if product is None or not product.in_stock or product.current_price is None:
            scheduled.status = ScheduledDealStatus.CANCELLED_STOCK
            scheduled.cancellation_reason = "Amazon no informa una oferta disponible con stock"
            self._park_deal(scheduled, "out_of_stock")
            await self.repo.update(scheduled)
            self._notify_admin(
                f"⚠️ Oferta cancelada automáticamente: {scheduled.title} está sin stock."
            )
            return

        old_price = Decimal(str(scheduled.offer_price))
        current_price = Decimal(str(product.current_price)).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        maximum_price = old_price * Decimal("1.10")
        if old_price > 0 and current_price > maximum_price:
            scheduled.status = ScheduledDealStatus.CANCELLED_PRICE
            scheduled.cancellation_reason = (
                f"Precio subio de {old_price:.2f} EUR a {current_price:.2f} EUR"
            )
            self._park_deal(scheduled, "price_increase")
            await self.repo.update(scheduled)
            self._notify_admin(
                f"⚠️ Oferta cancelada automáticamente: {scheduled.title} "
                f"ha subido de {old_price:.2f}€ a {current_price:.2f}€."
            )
            return

        if await self._reject_low_discount(scheduled, current_price):
            return
        # La comprobación previa no cambia el precio de partida: el límite se mide siempre contra él.
        if scheduled.scheduled_at > now:
            return
        self._update_price(scheduled, current_price)
        await self._send(scheduled, now, product)

    def _update_price(self, scheduled: ScheduledDeal, price: Decimal) -> None:
        """El precio de ahora y los textos con él (ADR-034). El de la ficha se cambia al publicarla."""
        old = self._quote_of(scheduled)
        self._start = self._recalculated(scheduled)
        if price == old.price:
            return
        new = Quote(price, old.previous, self._discount(price, old.previous))
        title = title_text(scheduled.title, old, new)
        text, removed = telegram_text(scheduled.telegram_text, old, new)
        text = self._with_link(scheduled, text, removed) or self.generator.generate_text(
            title=title, current_price=float(price), previous_price=float(old.previous) if old.previous else None,
            discount_pct=new.discount, affiliate_url=scheduled.affiliate_url, recommended=_recommended(scheduled),
        )
        # Los de la ficha se miran ya: después de enviar no se puede echar atrás.
        self._web_title(scheduled.deal, new)
        _, removed_from_web = self._web_texts(scheduled.deal, new)
        scheduled.title, scheduled.telegram_text = title, text
        scheduled.offer_price, scheduled.discount_percentage = price, new.discount
        logger.info("Programación %s: el precio pasa de %s a %s EUR", scheduled.id, old.price, price)
        if removed := list(dict.fromkeys([*removed, *removed_from_web])):
            note = REMOVED + "; ".join(f"«{sentence}»" for sentence in removed)
            logger.warning("Programación %s. %s", scheduled.id, note)
            scheduled.cancellation_reason = note[:500]

    @staticmethod
    def _quote_of(scheduled: ScheduledDeal) -> Quote:
        previous = scheduled.regular_price
        return Quote(
            Decimal(str(scheduled.offer_price)), Decimal(str(previous)) if previous else None, scheduled.discount_percentage,
        )

    @staticmethod
    def _with_link(scheduled: ScheduledDeal, text: str, removed: list[str]) -> str:
        """Si el enlace iba en una frase que se ha quitado, vuelve debajo del título."""
        if not text or scheduled.affiliate_url in text or not any("http" in sentence for sentence in removed):
            return text
        first, _, rest = text.partition("\n")
        link = f"🛒 {scheduled.affiliate_url}"
        blocks = [first, link, rest.strip("\n")] if first.startswith("🍄") else [link, text]
        return "\n\n".join(block for block in blocks if block)

    def _old_quotes(self, deal, new: Quote) -> list[Quote]:
        """Los precios que pueden citar los textos de la ficha: el de partida y el que tiene ahora.
        Ninguno si sale al precio programado: lo que escribió el dueño para él no se toca."""
        quotes = [Quote(Decimal(str(deal.current_price)), new.previous, deal.discount_percentage)]
        if self._start is not None:
            start = Quote(Decimal(str(self._start[2])), new.previous, self._start[3])
            if start.price == new.price:
                return []
            quotes.insert(0, start)
        return [quote for quote in quotes if quote.price != new.price]

    def _web_title(self, deal, new: Quote) -> str:
        title = deal.title
        for old in self._old_quotes(deal, new):
            title = title_text(title, old, new)
        return title

    def _web_texts(self, deal, new: Quote) -> tuple[dict[str, str], list[str]]:
        """Resumen y descripción de la ficha con el precio nuevo, y lo que se quita."""
        texts = {name: getattr(deal, name) for name in ("short_description", "description") if getattr(deal, name)}
        removed = []
        for old in self._old_quotes(deal, new):
            for name, text in texts.items():
                texts[name], dropped = web_text(text, old, new)
                removed += dropped
        return texts, removed

    def _update_deal(self, scheduled: ScheduledDeal, at: datetime, product: ProductPreview | None = None) -> None:
        """La ficha, con el precio al que ha salido. Con la web pendiente sigue sin publicarse."""
        deal = scheduled.deal
        if scheduled.asin:
            new = self._quote_of(scheduled)
            try:
                deal.title = self._web_title(deal, new)
            except PriceInTitle:
                # Ya ha salido, y se comprobó antes: la ficha ha cambiado mientras se enviaba.
                logger.error("Programación %s: revisa el título de su ficha, habla de otro precio", scheduled.id)
            texts, _ = self._web_texts(deal, new)
            for name, text in texts.items():
                setattr(deal, name, text)
            deal.current_price, deal.discount_percentage = new.price, new.discount
            deal.savings_amount = self._savings(new.price, new.previous)
            if new.previous:
                deal.previous_price = new.previous
        if product is not None and product.shipping_type:
            deal.shipping_info = product.shipping_type
        if scheduled.web_ready:
            deal.status = "active"
            deal.published_at = at
            deal.offer_price = deal.current_price  # con el que la compara la revisión diaria

    async def _reject_expired(self, scheduled: ScheduledDeal, now: datetime) -> bool:
        """Al programarla era anterior a la caducidad, pero ha salido con retraso o la han
        cambiado. La ficha vuelve a borrador normal, que la revisión diaria no toca."""
        expires_at = getattr(scheduled.deal, "expires_at", None)
        if expires_at is None or expires_at > now:
            return False
        logger.info("Programación %s cancelada: su chollo ya ha caducado", scheduled.id)
        scheduled.status = ScheduledDealStatus.CANCELLED_STOCK
        scheduled.cancellation_reason = EXPIRED
        self._park_deal(scheduled, None)
        await self.repo.update(scheduled)
        self._notify_admin(f"⚠️ Oferta cancelada automáticamente: {scheduled.title}. {EXPIRED}.")
        return True

    async def _reject_low_discount(self, scheduled: ScheduledDeal, price: Decimal) -> bool:
        """Con el precio de ahora no llega al mínimo: se cancela sin salir en ningún sitio.
        El motivo queda en el panel y se avisa al canal Admin. La ficha vuelve a borrador, y la
        revisión diaria solo la recupera si vuelve a llegar al mínimo."""
        try:
            ensure_discount(price, scheduled.regular_price)
        except DiscountTooLow as exc:
            logger.info("Programación %s cancelada: %s", scheduled.id, exc)
            scheduled.status = ScheduledDealStatus.CANCELLED_PRICE
            scheduled.cancellation_reason = f"{exc} (precio al comprobarlo: {price:.2f} €)"
            self._park_deal(scheduled, LOW_DISCOUNT)
            await self.repo.update(scheduled)
            self._notify_admin(f"⚠️ Oferta cancelada automáticamente: {scheduled.title}. {scheduled.cancellation_reason}.")
            return True
        return False

    async def _mark_published(
        self, scheduled: ScheduledDeal, destination_channel_id: str, now: datetime, product: ProductPreview | None = None,
    ) -> None:
        self._update_deal(scheduled, now, product)
        # Después de actualizar el deal: el registro guarda el precio publicado.
        await self._record(scheduled, destination_channel_id)
        await self._send_whatsapp_copy(scheduled, destination_channel_id)
        await self._announce(scheduled, destination_channel_id)
        await self._finish(scheduled)
        await self._announce_on_web(scheduled, destination_channel_id)

    @staticmethod
    def _park_deal(scheduled: ScheduledDeal, reason: str | None) -> None:
        """Programación cancelada: su ficha web nunca llegó a publicarse, así que
        vuelve a borrador (como al cancelar a mano en ScheduleService). Si se
        quedase en «scheduled» con la hora ya pasada, no la activa nadie y
        aparece para siempre como programada en el admin.

        `parked_reason` lo marca como aparcado por el sistema: la revisión
        diaria (`price_check`) lo vuelve a consultar y lo publica como «Sin
        oferta» o «Activo» cuando vuelva a estar disponible."""
        deal = scheduled.deal
        if deal is not None and deal.status == "scheduled":
            deal.status = "draft"
            deal.scheduled_for = None
            deal.parked_reason = reason

    async def _send(self, scheduled: ScheduledDeal, now: datetime, product: ProductPreview | None = None) -> None:
        """Una del dueño. Con la web pendiente sale igual en Telegram y en las redes."""
        destination = self._channel_of(scheduled)
        if not destination:
            raise RuntimeError("TELEGRAM_MAIN_CHANNEL_ID no configurado")
        post = await self._prepare_post(scheduled)
        if (scheduled := await self._claim(scheduled, now)) is None:
            return
        if not await self._deliver(scheduled, post, destination):
            last_err = getattr(self.bot, "last_error", None)
            raise RuntimeError(f"Telegram rechazo la publicacion{f': {last_err}' if last_err else ''}")
        await self._mark_published(scheduled, destination, now, product)

    async def _prepare_post(self, scheduled: ScheduledDeal) -> ReadyPost:
        """Tarjeta de oferta con el precio ya verificado (o, si no se puede, la
        foto original). Antes de reservar: aquí un fallo aún se puede repetir."""
        auto = _is_auto(scheduled)
        return await prepare_post(
            self.bot,
            self.generator,
            text=scheduled.telegram_text,
            image_url=scheduled.image_url,
            current_price=scheduled.offer_price,
            previous_price=scheduled.regular_price,
            discount=scheduled.discount_percentage,
            store=scheduled.store_name if auto else store_name_of(getattr(scheduled, "deal", None)),
            automatic=auto,
            recommended=_recommended(scheduled),
        )

    async def _deliver(self, scheduled: ScheduledDeal, post: ReadyPost, chat_id: str) -> bool:
        """La tarjeta y el texto enviados se guardan para la copia de WhatsApp."""
        publish = None
        if self.main_channel is not None and self.main_channel.handles(chat_id):
            since = self.auto_policy.doubts_since(scheduled) if _is_auto(scheduled) and self.auto_policy else None
            publish = partial(self.main_channel.publish, doubts_since=since, **self._relay_of(scheduled))
        self._maybe_sent = True
        try:
            sent = await deliver_post(self.bot, post, chat_id, publish)
        except TelegramPublicationConflict:
            self._maybe_sent = False  # salta antes de enviar nada
            raise
        self._maybe_sent = sent is not None
        self._card = sent.card if sent else None
        self._sent_text = sent.text if sent else None
        self._in_doubt = sent is not None and in_doubt(self.bot, automatic=post.automatic)
        if self._in_doubt and publish is None:
            await record_doubt(
                self.session, self.bot, self.admin_chat_id, channel_id=chat_id, **self._relay_of(scheduled)
            )
        return sent is not None

    async def _finish(self, scheduled: ScheduledDeal) -> None:
        """Una del dueño en duda sigue reservada: la cierra `_close_unconfirmed` cuando se sepa."""
        if self._in_doubt and not _is_auto(scheduled):
            scheduled.cancellation_reason = CHECKING
        else:
            scheduled.status = ScheduledDealStatus.PUBLISHED
            if not (scheduled.cancellation_reason or "").startswith(REMOVED):
                scheduled.cancellation_reason = None
        await self.repo.update(scheduled)

    async def _send_whatsapp_copy(self, scheduled: ScheduledDeal, channel_id: str) -> None:
        """Después de registrar: el segundo envío pisa `bot.last_message_id`.
        En un hilo: son hasta tres peticiones HTTP bloqueantes."""
        if self.whatsapp_auto(channel_id):
            return
        await asyncio.to_thread(
            send_whatsapp_copy,
            self.bot,
            chat_id=self.admin_chat_id,
            telegram_text=self._sent_text or scheduled.telegram_text,
            image_url=scheduled.image_url,
            image_bytes=self._card,
            automatic=_is_auto(scheduled),
        )

    async def _announce(self, scheduled: ScheduledDeal, channel_id: str) -> None:
        """Avisa de la publicación (otras redes se suscriben). Nunca lanza."""
        await events.publish(events.DealPostPublished(
            session=self.session,
            channel_id=channel_id,
            text=self._sent_text or scheduled.telegram_text,
            deal_id=getattr(scheduled, "deal_id", None),
            card=self._card,
            image_url=scheduled.image_url,
            download=getattr(self.bot, "download_image", None),
            whatsapp_text=to_whatsapp_text(self._sent_text or scheduled.telegram_text),
            automatic=_is_auto(scheduled),
        ))

    async def _announce_on_web(self, scheduled: ScheduledDeal, channel_id: str) -> None:
        """Está en la web y ha salido de verdad: mandarlo a Admin no cuenta. Nunca lanza."""
        if scheduled.deal.status == "active" and channel_id != self.admin_chat_id:
            await events.publish(events.DealPublished(self.session, scheduled.deal_id))

    async def _record(self, scheduled: ScheduledDeal, channel_id: str) -> None:
        if self.publications is None:
            return
        try:
            await self._record_unsafe(scheduled, channel_id)
        except Exception:
            # Ya está publicado: un fallo del registro no puede marcarlo como
            # error ni hacer que se vuelva a publicar.
            logger.exception("No se pudo registrar la publicación de %s", scheduled.id)

    async def _record_unsafe(self, scheduled: ScheduledDeal, channel_id: str) -> None:
        await self.publications.record(
            deal_id=getattr(scheduled, "deal_id", None),
            channel_id=channel_id,
            text=self._sent_text or scheduled.telegram_text,
            image_url=scheduled.image_url,
            message_id=getattr(self.bot, "last_message_id", None),
        )

    @staticmethod
    def _discount(current: Decimal, regular: Decimal | None) -> int:
        return shown_discount(current, regular)

    @staticmethod
    def _savings(current: Decimal, regular: Decimal | None) -> Decimal | None:
        if not regular or regular <= current:
            return None
        return (regular - current).quantize(Decimal("0.01"))

    def _notify_admin(self, text: str) -> None:
        if self.admin_chat_id:
            self.bot.send_admin_notification(text, chat_id=self.admin_chat_id)


async def _run(settings: Settings) -> int:
    if not settings.database_url:
        logger.error("DATABASE_URL no configurada para el worker de programaciones")
        return 0
    # Composición: este módulo solo conoce el puerto `AutoDealPolicy`.
    from app.modules.deal_autopilot.application.policy import build_auto_policy

    async with job_session(settings) as session:
        try:
            worker = ScheduledPublicationWorker(
                session,
                ScheduledDealRepository(session),
                AmazonProductClient(settings),
                TelegramBot(settings.telegram_bot_token),
                settings.telegram_main_channel_id,
                settings.telegram_admin_channel_id,
                publications=PublicationRecorder(
                    TelegramPublicationRepository(session), DealRepository(session), settings, "scheduled"
                ),
                whatsapp_auto=lambda channel_id: whatsapp_publishes(channel_id, settings),
                auto_policy=build_auto_policy(session, settings),
                main_channel=build_main_channel_publisher(session, settings),
            )
            count = await worker.process_due()
            await session.commit()
            if count:
                logger.info("Worker de programaciones proceso %d chollo(s)", count)
            return count
        except Exception:
            await session.rollback()
            logger.exception("Fallo global del worker de programaciones")
            return 0


def run_due_scheduled_publications(settings: Settings) -> int:
    return asyncio.run(_run(settings))
