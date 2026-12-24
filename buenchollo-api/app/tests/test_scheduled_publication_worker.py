import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.modules.products.domain.entities import ProductPreview
from app.modules.scheduled_deals.application.publication_worker import CHECKING, ScheduledPublicationWorker
from app.modules.scheduled_deals.domain.models import ScheduledDealStatus


class FakeRepository:
    def __init__(self, scheduled):
        self.scheduled = scheduled

    async def get_pending_ids_until(self, horizon):
        return [self.scheduled.id]

    async def lock_schedule(self):
        pass

    async def get_unconfirmed_ids(self, claimed_before):
        return []

    async def lock_pending(self, scheduled_id):
        return self.scheduled

    async def lock_unconfirmed(self, scheduled_id):
        return self.scheduled

    async def update(self, scheduled):
        return scheduled


class FakeSession:
    async def commit(self):
        pass

    async def rollback(self):
        pass


class FakeVerifier:
    def __init__(self, product):
        self.product = product

    def get_product_preview(self, asin):
        return self.product


class FakeBot:
    def __init__(self, publish_ok=True):
        self.publish_ok = publish_ok
        self.posts = []
        # Versión WhatsApp (texto plano, sin entidades) enviada tras publicar
        self.whatsapp_copies = []
        self.admin_messages = []

    def send_preformatted(self, **payload):
        (self.posts if payload["entities"] else self.whatsapp_copies).append(payload)
        return self.publish_ok

    def send_admin_notification(self, text, chat_id=None):
        self.admin_messages.append((text, chat_id))
        return True


def scheduled_deal():
    deal = SimpleNamespace(
        current_price=Decimal("100.00"),
        discount_percentage=20,
        savings_amount=Decimal("20.00"),
        shipping_info=None,
        short_description="Descripción",
        expires_at=None,
        status="scheduled",
        published_at=None,
    )
    return SimpleNamespace(
        id="schedule-id",
        asin="B0D9WH9WLD",
        web_ready=True,
        title="Producto",
        offer_price=Decimal("100.00"),
        regular_price=Decimal("125.00"),
        discount_percentage=20,
        telegram_text="🍄 Producto\n\n💶 Precio: 100.00 €",
        telegram_channel_id="-100-destination",
        description_web="Descripción web",
        affiliate_url="https://amazon.es/dp/B0D9WH9WLD",
        image_url="https://images.test/product.jpg",
        scheduled_at=datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc),
        status=ScheduledDealStatus.SCHEDULED,
        cancellation_reason=None,
        deal=deal,
    )


def worker_for(scheduled, product, bot=None):
    bot = bot or FakeBot()
    worker = ScheduledPublicationWorker(
        FakeSession(),
        FakeRepository(scheduled),
        FakeVerifier(product),
        bot,
        main_channel_id="-100-main",
        admin_chat_id="123-admin",
    )
    return worker, bot


@pytest.mark.asyncio
async def test_telegram_only_publishes_without_activating_incomplete_web_deal():
    scheduled = scheduled_deal()
    scheduled.web_ready = False
    scheduled.asin = None
    scheduled.offer_price = Decimal("0")
    scheduled.deal.status = "draft"
    worker, bot = worker_for(scheduled, None)

    await worker.process_due(datetime.now(timezone.utc))

    assert scheduled.status == ScheduledDealStatus.PUBLISHED
    assert scheduled.deal.status == "draft"
    # Borrador de una programación solo-Telegram: no lo aparca el sistema.
    assert getattr(scheduled.deal, "parked_reason", None) is None
    assert len(bot.posts) == 1
    assert [copy["chat_id"] for copy in bot.whatsapp_copies] == ["123-admin"]


@pytest.mark.asyncio
async def test_missing_web_category_still_sends_telegram_after_product_verification():
    scheduled = scheduled_deal()
    scheduled.web_ready = False
    scheduled.deal.status = "draft"
    product = ProductPreview(current_price=100.0, in_stock=True)
    worker, bot = worker_for(scheduled, product)

    await worker.process_due(datetime.now(timezone.utc))

    assert scheduled.status == ScheduledDealStatus.PUBLISHED
    assert scheduled.deal.status == "draft"
    assert len(bot.posts) == 1


@pytest.mark.asyncio
async def test_publica_web_y_telegram_si_precio_y_stock_se_mantienen():
    scheduled = scheduled_deal()
    product = ProductPreview(current_price=100.0, in_stock=True, shipping_type="Prime")
    worker, bot = worker_for(scheduled, product)

    processed = await worker.process_due(datetime.now(timezone.utc))

    assert processed == 1
    assert scheduled.status == ScheduledDealStatus.PUBLISHED
    assert scheduled.deal.status == "active"
    assert scheduled.deal.shipping_info == "Prime"
    assert len(bot.posts) == 1
    assert bot.posts[0]["chat_id"] == "-100-destination"
    assert len(bot.whatsapp_copies) == 1
    whatsapp = bot.whatsapp_copies[0]
    assert whatsapp["chat_id"] == "123-admin"  # nunca al canal público
    assert whatsapp["image_url"] == bot.posts[0]["image_url"]
    assert whatsapp["text"].startswith("🔥 *")
    assert bot.admin_messages == []


@pytest.mark.asyncio
async def test_usa_canal_principal_para_programaciones_anteriores_sin_destino():
    scheduled = scheduled_deal()
    scheduled.telegram_channel_id = None
    product = ProductPreview(current_price=100.0, in_stock=True)
    worker, bot = worker_for(scheduled, product)

    await worker.process_due(datetime.now(timezone.utc))

    assert bot.posts[0]["chat_id"] == "-100-main"


@pytest.mark.asyncio
async def test_actualiza_precio_descuento_y_texto_si_variacion_es_hasta_diez_por_ciento():
    scheduled = scheduled_deal()
    product = ProductPreview(current_price=108.0, in_stock=True)
    worker, bot = worker_for(scheduled, product)

    await worker.process_due(datetime.now(timezone.utc))

    assert scheduled.status == ScheduledDealStatus.PUBLISHED
    assert scheduled.offer_price == Decimal("108.00")
    assert scheduled.discount_percentage == 14
    assert len(bot.posts) == 1
    assert "108,00" in bot.posts[0]["text"] and "100" not in bot.posts[0]["text"]


HAND_WRITTEN = (
    "🍄 Producto, el que yo uso 🔥\n\n🚚 Llega mañana\n\n🛒 https://link.amazon/B0ABC\n\n✏️Escrito a mano\n\n"
    "🔗 Todos los chollos en nuestra web\n\n#Hogar"
)


@pytest.mark.asyncio
@pytest.mark.parametrize("price", [95.0, 108.0])
async def test_un_cambio_de_precio_no_borra_lo_escrito_a_mano(price):
    scheduled = scheduled_deal()
    scheduled.telegram_text = HAND_WRITTEN + "\n\n"
    worker, bot = worker_for(scheduled, ProductPreview(current_price=price, in_stock=True))

    await worker.process_due(datetime.now(timezone.utc))

    assert scheduled.telegram_text == HAND_WRITTEN
    sent = bot.posts[0]["text"]  # sin tarjeta, con el precio nuevo a la vista
    assert f"{price:.0f},00" in sent
    assert all(line in sent for line in HAND_WRITTEN.split("\n") if line)


async def publish_after_price_change(phrase, old="70", new=76.0, previous="100", discount=30, **deal):
    scheduled = scheduled_deal()
    scheduled.offer_price, scheduled.regular_price = Decimal(old), Decimal(previous)
    scheduled.discount_percentage = discount
    scheduled.telegram_text = HAND_WRITTEN.replace("Escrito a mano", phrase)
    vars(scheduled.deal).update(deal)
    worker, bot = worker_for(scheduled, ProductPreview(current_price=new, in_stock=True))
    await worker.process_due(datetime.now(timezone.utc))
    return bot.posts[0]["text"]


@pytest.mark.asyncio
@pytest.mark.parametrize("phrase", [
    "¡Un 30 % de descuento!", "Un 30% menos", "Un 30 por ciento menos", "Baja 30", "-30", "Treinta por ciento menos",
    "Ahorras 30 €", "Ahorro de 30,00 euros", "Te quedas 30€ en el bolsillo",
    "A 70,- €", "Por €70", "Se queda en 70", "Por 70,00", "**70** €", "70'00 €", "A 70 pavos", "Setenta euros",
    "Precio mínimo histórico", "A mitad de precio", "Más barato que nunca", "💰 Ahorro: 30 €\nCaro no es",
])
async def test_con_un_posible_dato_viejo_se_rehace_el_texto(phrase):
    sent = await publish_after_price_change(phrase)

    assert phrase not in sent and "#Hogar" not in sent  # rehecho entero
    assert "76,00" in sent and "24" in sent
    assert not re.search(r"(?<!\d)(?:70|30)(?!\d)", sent)


@pytest.mark.asyncio
@pytest.mark.parametrize("phrase, old, new", [
    ("Por 1 299", "1299.00", 1250.0), ("Por 1.299", "1299.00", 1250.0), ("Por menos de 70", "69.99", 65.0),
    ("Por 48,5", "48.50", 45.0), ("Te ahorras 101", "1299.00", 1250.0),
])
async def test_tambien_redondeado_y_con_miles(phrase, old, new):
    assert phrase not in await publish_after_price_change(phrase, old, new, previous="1400", discount=7)


@pytest.mark.asyncio
@pytest.mark.parametrize("phrase", ["Pantalla de 55 pulgadas y 170 Hz", "Batería de 7000 mAh 🔋", "Modelo 7030"])
async def test_otras_cifras_no_rehacen_el_texto(phrase):
    sent = await publish_after_price_change(phrase)

    assert phrase in sent and "#Hogar" in sent and "76,00" in sent


@pytest.mark.asyncio
async def test_lo_que_no_es_el_precio_se_conserva_en_la_linea_de_fin():
    line = "⚠️ Finaliza el domingo a las 23:59"
    assert line in await publish_after_price_change(f"Escrito a mano\n\n{line}")


@pytest.mark.asyncio
@pytest.mark.parametrize("description, saved", [("Ahorras 30 € con esta oferta", 70), ("Se queda en 65", 65)])
async def test_al_rehacer_no_vuelve_el_dato_viejo_desde_la_descripcion(description, saved):
    """El segundo caso es de una ficha guardada a 65 que ya había subido a 70."""
    sent = await publish_after_price_change("Ahorras 30 €", short_description=description, current_price=Decimal(saved))

    assert description not in sent and "✏️" not in sent and "76,00" in sent


@pytest.mark.asyncio
async def test_cancela_y_avisa_si_precio_supera_diez_por_ciento():
    scheduled = scheduled_deal()
    product = ProductPreview(current_price=111.0, in_stock=True)
    worker, bot = worker_for(scheduled, product)

    await worker.process_due(datetime.now(timezone.utc))

    assert scheduled.status == ScheduledDealStatus.CANCELLED_PRICE
    # La ficha vuelve a borrador: si no, se queda «programada» para siempre.
    assert scheduled.deal.status == "draft"
    assert scheduled.deal.scheduled_for is None
    # Aparcado por el sistema: la revisión diaria lo volverá a consultar.
    assert scheduled.deal.parked_reason == "price_increase"
    assert bot.posts == []
    assert "ha subido de 100.00€ a 111.00€" in bot.admin_messages[0][0]


@pytest.mark.asyncio
@pytest.mark.parametrize("saved, previous, now_at, shown", [
    ("619.90", "619.99", 619.90, 0),  # el caso real del 2026-12-23
    ("100", "125", 109.0, None), ("100", "115", 104.2, 9), ("90", "100", 90.6, 9), ("90", "100", 90.5, None),
    ("33.38", "36.99", 33.38, None),  # 9,76 %: se enseña 10 %
    ("95", "100", 80.0, None),  # guardada por debajo, pero ha bajado
    ("100", "100", 100.0, 0), ("100", "90", 100.0, 0), ("100", None, 100.0, None),
])
async def test_por_debajo_del_descuento_minimo_no_sale(saved, previous, now_at, shown, monkeypatch):
    announced = []

    async def record(event):
        announced.append(event)

    monkeypatch.setattr("app.modules.scheduled_deals.application.publication_worker.events.publish", record)
    scheduled = scheduled_deal()
    scheduled.offer_price = Decimal(saved)
    scheduled.regular_price = Decimal(previous) if previous else None
    worker, bot = worker_for(scheduled, ProductPreview(current_price=now_at, in_stock=True))

    await worker.process_due(datetime.now(timezone.utc))

    if shown is None:
        assert scheduled.status == ScheduledDealStatus.PUBLISHED and len(bot.posts) == len(announced) == 1
        return
    assert scheduled.status == ScheduledDealStatus.CANCELLED_PRICE  # final: no se reintenta
    assert f"es del {shown} % y el mínimo es el 10 %" in scheduled.cancellation_reason
    assert (scheduled.deal.status, scheduled.deal.parked_reason) == ("draft", "low_discount")
    assert bot.posts == bot.whatsapp_copies == announced == []
    [(message, chat)] = bot.admin_messages
    assert f"es del {shown} %" in message and scheduled.title in message and chat == "123-admin"


@pytest.mark.asyncio
@pytest.mark.parametrize("price, in_stock, previous, sends", [
    (111.0, True, "200", True),  # ha subido más de un 10 %
    (100.0, False, "125", True),  # sin stock
    (100.0, True, "105", True),  # no llega al descuento mínimo
    (100.0, True, "125", False),  # Telegram falla al enviarla
])
async def test_los_avisos_van_a_admin_y_nunca_al_canal_principal(price, in_stock, previous, sends):
    scheduled = scheduled_deal()
    scheduled.telegram_channel_id, scheduled.regular_price = "-100-main", Decimal(previous)
    worker, bot = worker_for(scheduled, ProductPreview(current_price=price, in_stock=in_stock), FakeBot(publish_ok=sends))

    await worker.process_due(datetime.now(timezone.utc))

    assert scheduled.status != ScheduledDealStatus.PUBLISHED
    assert [chat for _, chat in bot.admin_messages] == ["123-admin"]
    # Al principal solo se intenta mandar el chollo, y solo si había pasado las comprobaciones.
    assert len(bot.posts) == (0 if sends else 1) and bot.whatsapp_copies == []


@pytest.mark.asyncio
@pytest.mark.parametrize("asin", [None, "B0D9WH9WLD"])
async def test_con_la_web_pendiente_cuenta_el_precio_guardado(asin):
    scheduled = scheduled_deal()
    scheduled.asin, scheduled.web_ready, scheduled.regular_price = asin, False, Decimal("101")
    worker, bot = worker_for(scheduled, ProductPreview(current_price=60.0, in_stock=True))

    await worker.process_due(datetime.now(timezone.utc))

    assert scheduled.status == ScheduledDealStatus.CANCELLED_PRICE and bot.posts == []


@pytest.mark.asyncio
async def test_se_cancela_ya_en_la_comprobacion_de_cinco_minutos_antes():
    """Así deja libre su hora."""
    now = datetime(2026, 7, 20, 10, 0, tzinfo=timezone.utc)
    scheduled = scheduled_deal()
    scheduled.scheduled_at, scheduled.regular_price = now.replace(minute=5), Decimal("105")
    worker, _ = worker_for(scheduled, ProductPreview(current_price=100.0, in_stock=True))

    await worker.process_due(now)

    assert scheduled.status == ScheduledDealStatus.CANCELLED_PRICE


@pytest.mark.asyncio
async def test_cancela_y_avisa_si_no_hay_stock():
    scheduled = scheduled_deal()
    product = ProductPreview(current_price=100.0, in_stock=False)
    worker, bot = worker_for(scheduled, product)

    await worker.process_due(datetime.now(timezone.utc))

    assert scheduled.status == ScheduledDealStatus.CANCELLED_STOCK
    # La ficha vuelve a borrador: si no, se queda «programada» para siempre.
    assert scheduled.deal.status == "draft"
    assert scheduled.deal.scheduled_for is None
    assert scheduled.deal.parked_reason == "out_of_stock"
    assert bot.posts == []
    assert "sin stock" in bot.admin_messages[0][0]


@pytest.mark.asyncio
async def test_precomprueba_cinco_minutos_antes_sin_publicar():
    now = datetime(2026, 7, 20, 10, 0, tzinfo=timezone.utc)
    scheduled = scheduled_deal()
    scheduled.scheduled_at = now.replace(minute=5)
    product = ProductPreview(current_price=98.0, in_stock=True)
    worker, bot = worker_for(scheduled, product)

    await worker.process_due(now)

    assert scheduled.status == ScheduledDealStatus.SCHEDULED
    assert scheduled.offer_price == Decimal("98.00")
    assert scheduled.deal.status == "scheduled"
    assert bot.posts == []


class FakePublications:
    def __init__(self):
        self.recorded = []

    async def record(self, **kwargs):
        self.recorded.append(kwargs)


@pytest.mark.asyncio
async def test_registra_la_publicacion_enviada_por_el_programador():
    scheduled = scheduled_deal()
    scheduled.deal_id = "deal-1"
    scheduled.scheduled_at = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)
    product = ProductPreview(current_price=100.0, in_stock=True)
    publications = FakePublications()
    worker, bot = worker_for(scheduled, product)
    worker.publications = publications

    await worker.process_due(datetime(2026, 1, 1, 10, 1, tzinfo=timezone.utc))

    assert scheduled.status == ScheduledDealStatus.PUBLISHED
    [record] = publications.recorded
    assert record["deal_id"] == "deal-1" and record["channel_id"] == "-100-destination"
    assert record["text"] == scheduled.telegram_text and record["image_url"] == scheduled.image_url


@pytest.mark.asyncio
async def test_registra_tambien_la_publicacion_solo_telegram():
    scheduled = scheduled_deal()
    scheduled.deal_id = "deal-2"
    scheduled.web_ready = False
    scheduled.asin = None
    scheduled.offer_price = Decimal("0")
    publications = FakePublications()
    worker, _ = worker_for(scheduled, None)
    worker.publications = publications

    await worker.process_due(datetime.now(timezone.utc))

    assert [r["deal_id"] for r in publications.recorded] == ["deal-2"]


@pytest.mark.asyncio
async def test_un_fallo_al_registrar_no_deshace_la_publicacion_ni_la_repite():
    class BrokenPublications:
        async def record(self, **kwargs):
            raise RuntimeError("BD caída")

    scheduled = scheduled_deal()
    scheduled.deal_id = "deal-1"
    product = ProductPreview(current_price=90.0, in_stock=True)
    worker, bot = worker_for(scheduled, product)
    worker.publications = BrokenPublications()

    await worker.process_due(datetime(2026, 1, 1, 10, 1, tzinfo=timezone.utc))

    assert scheduled.status == ScheduledDealStatus.PUBLISHED
    assert len(bot.posts) == 1 and bot.admin_messages == []


@pytest.mark.asyncio
async def test_registra_el_precio_ya_actualizado_del_chollo():
    seen = {}

    class SpyPublications:
        async def record(self, **kwargs):
            seen["deal_price"] = scheduled.deal.current_price

    scheduled = scheduled_deal()
    scheduled.deal_id = "deal-1"
    worker, _ = worker_for(scheduled, ProductPreview(current_price=95.0, in_stock=True))
    worker.publications = SpyPublications()

    await worker.process_due(datetime(2026, 1, 1, 10, 1, tzinfo=timezone.utc))

    assert seen["deal_price"] == Decimal("95.00")


class TransactionalStore:
    """Repo y sesión falsos con semántica de transacción: el estado de las
    programaciones solo persiste con commit y rollback vuelve a lo confirmado."""

    def __init__(self, items, fail_update_for=None):
        self.items = {s.id: s for s in items}
        self.committed = {s.id: s.status for s in items}
        self.fail_update_for = fail_update_for
        self.locked_elsewhere = set()

    async def get_pending_ids_until(self, horizon):
        return [i for i, status in self.committed.items() if status == ScheduledDealStatus.SCHEDULED]

    async def lock_schedule(self):
        pass

    async def get_unconfirmed_ids(self, claimed_before):
        return []

    async def lock_pending(self, scheduled_id):
        scheduled = self.items[scheduled_id]
        if scheduled_id in self.locked_elsewhere or scheduled.status != ScheduledDealStatus.SCHEDULED:
            return None
        return scheduled

    async def lock_unconfirmed(self, scheduled_id):
        return await self.lock_pending(scheduled_id)

    async def update(self, scheduled):
        if scheduled.id == self.fail_update_for:
            raise RuntimeError("BD caída")
        return scheduled

    async def commit(self):
        self.committed = {i: s.status for i, s in self.items.items()}

    async def rollback(self):
        for i, status in self.committed.items():
            self.items[i].status = status


def _store_worker(store, bot):
    return ScheduledPublicationWorker(
        store,
        store,
        FakeVerifier(ProductPreview(current_price=100.0, in_stock=True)),
        bot,
        main_channel_id="-100-main",
        admin_chat_id="123-admin",
    )


@pytest.mark.asyncio
async def test_fallo_de_bd_en_la_segunda_no_deshace_ni_reenvia_la_primera():
    first, second = scheduled_deal(), scheduled_deal()
    first.id, second.id = "first", "second"
    store = TransactionalStore([first, second], fail_update_for="second")
    bot = FakeBot()
    worker = _store_worker(store, bot)
    now = datetime(2026, 1, 1, 10, 1, tzinfo=timezone.utc)

    processed = await worker.process_due(now)

    assert processed == 2
    assert store.committed == {
        "first": ScheduledDealStatus.PUBLISHED,
        "second": ScheduledDealStatus.SCHEDULED,
    }
    # La reserva se guarda antes de enviar: si la BD falla, la segunda no sale.
    assert len(bot.posts) == 1

    # Siguiente tick con la BD recuperada: sale la segunda, y solo una vez.
    store.fail_update_for = None
    assert await worker.process_due(now) == 1
    assert len(bot.posts) == 2
    assert store.committed["second"] == ScheduledDealStatus.PUBLISHED


@pytest.mark.asyncio
async def test_omite_la_programacion_bloqueada_por_otro_proceso():
    first, second = scheduled_deal(), scheduled_deal()
    first.id, second.id = "first", "second"
    store = TransactionalStore([first, second])
    store.locked_elsewhere.add("first")
    bot = FakeBot()

    processed = await _store_worker(store, bot).process_due(datetime(2026, 1, 1, 10, 1, tzinfo=timezone.utc))

    assert processed == 1
    assert store.committed == {
        "first": ScheduledDealStatus.SCHEDULED,
        "second": ScheduledDealStatus.PUBLISHED,
    }
    assert len(bot.posts) == 1


# ── Tarjeta de oferta (imagen «Simple claro») ────────────────────────────────

class CardBot(FakeBot):
    """Bot que sabe descargar la foto y enviar imágenes generadas."""

    def __init__(self, card_ok=True):
        super().__init__()
        self.card_ok = card_ok
        self.cards = []

    def download_image(self, url, deadline=None):
        import io

        from PIL import Image

        out = io.BytesIO()
        Image.new("RGB", (300, 300), (200, 30, 30)).save(out, format="PNG")
        return out.getvalue()

    def send_photo_bytes(self, content, chat_id=None, caption="", entities=None, deadline=None):
        self.cards.append({"content": content, "chat_id": chat_id, "caption": caption, "entities": entities})
        return self.card_ok


@pytest.mark.asyncio
async def test_publica_con_la_tarjeta_de_oferta_y_la_copia_de_whatsapp_tambien():
    scheduled = scheduled_deal()
    scheduled.deal.store = SimpleNamespace(name="Amazon")
    bot = CardBot()
    worker, _ = worker_for(scheduled, ProductPreview(current_price=100.0, in_stock=True), bot)

    await worker.process_due(datetime.now(timezone.utc))

    assert scheduled.status == ScheduledDealStatus.PUBLISHED
    assert bot.posts == []  # sin la foto original
    post, whatsapp = bot.cards
    assert post["chat_id"] == "-100-destination" and post["entities"]
    assert post["content"][:2] == b"\xff\xd8"  # JPEG
    assert whatsapp["chat_id"] == "123-admin" and whatsapp["content"] == post["content"]


@pytest.mark.asyncio
async def test_sin_precio_anterior_publica_la_foto_original():
    scheduled = scheduled_deal()
    scheduled.regular_price = None
    bot = CardBot()
    worker, _ = worker_for(scheduled, ProductPreview(current_price=100.0, in_stock=True), bot)

    await worker.process_due(datetime.now(timezone.utc))

    assert scheduled.status == ScheduledDealStatus.PUBLISHED
    assert bot.cards == [] and len(bot.posts) == 1


@pytest.mark.asyncio
async def test_si_telegram_rechaza_la_tarjeta_se_publica_con_la_foto_original():
    scheduled = scheduled_deal()
    bot = CardBot(card_ok=False)
    worker, _ = worker_for(scheduled, ProductPreview(current_price=100.0, in_stock=True), bot)

    await worker.process_due(datetime.now(timezone.utc))

    assert scheduled.status == ScheduledDealStatus.PUBLISHED
    assert len(bot.posts) == 1 and bot.posts[0]["image_url"] == "https://images.test/product.jpg"


@pytest.mark.asyncio
async def test_anuncia_el_chollo_publicado_por_el_bus(monkeypatch):
    from app.core import events

    published = []

    async def fake_publish(event):
        published.append(event)

    monkeypatch.setattr(events, "publish", fake_publish)
    scheduled = scheduled_deal()
    scheduled.deal_id = "deal-1"
    worker, bot = worker_for(scheduled, ProductPreview(current_price=100.0, in_stock=True))

    await worker.process_due(datetime.now(timezone.utc))

    assert scheduled.status == ScheduledDealStatus.PUBLISHED
    (event,) = published
    assert isinstance(event, events.DealPostPublished)
    assert (event.channel_id, event.deal_id, event.text) == ("-100-destination", "deal-1", bot.posts[0]["text"])
    assert event.image_url == "https://images.test/product.jpg"


@pytest.mark.asyncio
async def test_sin_publicar_no_se_anuncia(monkeypatch):
    from app.core import events

    published = []

    async def fake_publish(event):
        published.append(event)

    monkeypatch.setattr(events, "publish", fake_publish)
    worker, _ = worker_for(scheduled_deal(), ProductPreview(current_price=100.0, in_stock=True), FakeBot(publish_ok=False))

    await worker.process_due(datetime.now(timezone.utc))

    assert published == []


@pytest.mark.asyncio
@pytest.mark.parametrize("web_ready", [True, False])
async def test_una_atrasada_cuyo_chollo_ya_ha_caducado_no_sale(web_ready):
    now = datetime.now(timezone.utc)
    scheduled = scheduled_deal()
    scheduled.web_ready = web_ready
    if not web_ready:
        scheduled.asin = None
        scheduled.deal.status = "draft"
    scheduled.scheduled_at = now - timedelta(days=2)
    scheduled.deal.expires_at = now - timedelta(days=1)
    worker, bot = worker_for(scheduled, ProductPreview(current_price=100.0, in_stock=True))

    await worker.process_due(now)

    assert scheduled.status == ScheduledDealStatus.CANCELLED_STOCK and "caduc" in scheduled.cancellation_reason
    # Borrador normal, no aparcado: la revisión diaria no la publica por su cuenta.
    assert scheduled.deal.status == "draft" and getattr(scheduled.deal, "parked_reason", None) is None
    assert bot.posts == [] and len(bot.admin_messages) == 1 and scheduled.title in bot.admin_messages[0][0]


@pytest.mark.asyncio
async def test_una_atrasada_que_sigue_vigente_sale():
    now = datetime.now(timezone.utc)
    scheduled = scheduled_deal()
    scheduled.scheduled_at = now - timedelta(days=2)
    scheduled.deal.expires_at = now + timedelta(minutes=1)
    worker, bot = worker_for(scheduled, ProductPreview(current_price=100.0, in_stock=True))

    await worker.process_due(now)

    assert scheduled.status == ScheduledDealStatus.PUBLISHED and len(bot.posts) == 1


# ── Entrega sin confirmar de una manual ──────────────────────────────────────

class DoubtfulBot(CardBot):
    """Telegram no contesta: no se sabe si el post salió."""

    last_delivery_unknown = True

    def __init__(self):
        super().__init__(card_ok=False)
        self.publish_ok = False


@pytest.mark.asyncio
@pytest.mark.parametrize("with_card", [True, False])
@pytest.mark.parametrize("web_ready", [True, False])
async def test_manual_sin_confirmar_no_se_repite_pero_avisa(with_card, web_ready):
    scheduled = scheduled_deal()
    scheduled.web_ready = web_ready
    if not web_ready:
        scheduled.asin = None
    if not with_card:
        scheduled.regular_price = None
    scheduled.deal.store = SimpleNamespace(name="Amazon")
    bot = DoubtfulBot()
    worker, _ = worker_for(scheduled, ProductPreview(current_price=100.0, in_stock=True), bot)
    worker.whatsapp_auto = lambda channel_id: True

    await worker.process_due(datetime.now(timezone.utc))

    # Hasta saber si salió no cuenta como publicada, y sigue reservada para que nadie la repita.
    assert (scheduled.status, scheduled.cancellation_reason) == (ScheduledDealStatus.SCHEDULED, CHECKING)
    assert scheduled.claimed_at is not None
    assert len(bot.cards) + len(bot.posts) == 1 and bool(bot.cards) is with_card
    [(message, chat)] = bot.admin_messages
    assert "sin confirmar" in message and scheduled.title in message and chat == worker.admin_chat_id
