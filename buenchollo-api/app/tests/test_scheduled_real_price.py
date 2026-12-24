"""Una programada sale con el precio que tiene Amazon a su hora, o no sale."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.core import events
from app.modules.products.application.preview_product_from_url import (
    ProductProviderBusyError, ProductProviderUnavailableError,
)
from app.modules.products.domain.entities import ProductPreview
from app.modules.scheduled_deals.application import publication_worker
from app.modules.scheduled_deals.domain.models import ScheduledDealStatus
from app.modules.telegram.application import deal_photo
from app.tests.test_scheduled_publication_worker import CardBot, scheduled_deal, worker_for

HOUR = datetime(2026, 7, 20, 10, 0, tzinfo=timezone.utc)
TEXT = "🍄 Zumbador\n\n🛒 https://www.amazon.es/dp/B0D9WH9WLD\n\n✏️Ahorras 30 € y lo uso a diario.\n\n#Hogar"


@pytest.fixture(autouse=True)
def announced(monkeypatch):
    seen = []

    async def record(event):
        seen.append(event)

    monkeypatch.setattr(events, "publish", record)
    return seen


@pytest.fixture
def cards(monkeypatch):
    seen = []
    monkeypatch.setattr(deal_photo, "build_deal_card", lambda data, image: seen.append(data) or b"TARJETA")
    return seen


def saved(price="70", previous="100", discount=30, *, web_ready=True, text=TEXT, **changes):
    """Programada a 70 €, que antes costaba 100 €."""
    scheduled = scheduled_deal()
    vars(scheduled).update(
        deal_id="deal-1", offer_price=Decimal(price), regular_price=Decimal(previous) if previous else None,
        discount_percentage=discount, telegram_text=text, web_ready=web_ready, scheduled_at=HOUR, **changes,
    )
    vars(scheduled.deal).update(
        current_price=Decimal(price), discount_percentage=discount, savings_amount=Decimal("30"),
        title="Zumbador", short_description="Ahorras 30 €", description="Potente.\nSe queda en 70 €.\nCon funda.",
        status="scheduled" if web_ready else "draft", store=SimpleNamespace(name="Amazon"),
    )
    return scheduled


def amazon(price, in_stock=True):
    return ProductPreview(current_price=price, in_stock=in_stock)


@pytest.mark.asyncio
@pytest.mark.parametrize("web_ready", [True, False])
@pytest.mark.parametrize("price, discount, savings", [(76.0, 24, "24"), (71.5, 29, "28.50"), (64.5, 36, "35.50"), (77.0, 23, "23")])
async def test_sale_con_el_precio_de_ahora_en_todas_partes(web_ready, price, discount, savings, cards, announced):
    scheduled = saved(web_ready=web_ready)
    worker, bot = worker_for(scheduled, amazon(price), CardBot())

    await worker.process_due(HOUR)

    assert scheduled.status == ScheduledDealStatus.PUBLISHED
    [card] = cards
    assert (card.current_price, card.previous_price, card.discount) == (price, 100.0, discount)
    saving = f"Ahorras {savings.replace('.', ',')} €"
    [post] = [e for e in announced if isinstance(e, events.DealPostPublished)]
    assert saving in post.text and saving in post.whatsapp_text and "#Hogar" in post.text and post.card == b"TARJETA"
    deal = scheduled.deal
    assert (deal.current_price, deal.discount_percentage, deal.savings_amount) == (
        Decimal(str(price)), discount, Decimal(savings))
    assert deal.short_description == saving and deal.description.startswith("Potente.") and "70" not in deal.description
    assert deal.status == ("active" if web_ready else "draft")
    assert [m for m in bot.admin_messages] == []


@pytest.mark.asyncio
@pytest.mark.parametrize("web_ready", [True, False])
@pytest.mark.parametrize("price, reason", [(77.01, "Precio subio"), (95.0, "Precio subio")])
async def test_si_sube_mas_de_un_10_no_sale(web_ready, price, reason, cards, announced):
    scheduled = saved(web_ready=web_ready)
    worker, bot = worker_for(scheduled, amazon(price), CardBot())

    await worker.process_due(HOUR)

    assert scheduled.status == ScheduledDealStatus.CANCELLED_PRICE and reason in scheduled.cancellation_reason
    assert scheduled.deal.current_price == Decimal("70") and cards == announced == bot.cards == []
    if web_ready:  # la revisión diaria la recoge y va a la cola automática (ADR-033)
        assert (scheduled.deal.status, scheduled.deal.parked_reason) == ("draft", "price_increase")


@pytest.mark.asyncio
async def test_con_la_web_pendiente_y_sin_llegar_al_minimo_con_el_precio_real_no_sale(cards, announced):
    scheduled = saved("88", discount=12, web_ready=False)
    worker, _ = worker_for(scheduled, amazon(92.0), CardBot())
    await worker.process_due(HOUR)
    assert scheduled.status == ScheduledDealStatus.CANCELLED_PRICE and announced == []


@pytest.mark.asyncio
async def test_la_comprobacion_previa_no_mueve_el_precio_de_partida():
    """Si lo moviera, dos subidas seguidas de un 9 % pasarían el límite del 10 %."""
    scheduled = saved()
    worker, _ = worker_for(scheduled, amazon(76.0), CardBot())
    await worker.process_due(HOUR - timedelta(minutes=5))
    assert (scheduled.offer_price, scheduled.telegram_text) == (Decimal("70"), TEXT)

    worker, _ = worker_for(scheduled, amazon(82.0), CardBot())
    await worker.process_due(HOUR)
    assert scheduled.status == ScheduledDealStatus.CANCELLED_PRICE


@pytest.mark.asyncio
@pytest.mark.parametrize("web_ready", [True, False])
@pytest.mark.parametrize("error, waits", [
    (ProductProviderBusyError("429", rate_limited=True), True), (ProductProviderUnavailableError("credenciales"), False),
])
async def test_sin_respuesta_de_amazon_no_sale_a_ciegas(web_ready, error, waits, cards, announced):
    def fails(asin):
        raise error

    scheduled = saved(web_ready=web_ready)
    worker, bot = worker_for(scheduled, None, CardBot())
    worker.product_verifier = SimpleNamespace(get_product_preview=fails)
    await worker.process_due(HOUR)
    assert scheduled.status == (ScheduledDealStatus.SCHEDULED if waits else ScheduledDealStatus.ERROR)
    await worker.process_due(HOUR + timedelta(minutes=30))
    assert scheduled.status == ScheduledDealStatus.ERROR and scheduled.cancellation_reason
    assert cards == announced == bot.cards == bot.posts == []


@pytest.mark.asyncio
async def test_si_amazon_vuelve_a_tiempo_sale_con_su_precio(cards):
    answers = [ProductProviderBusyError("429"), amazon(76.0)]

    def ask(asin):
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    scheduled = saved()
    worker, _ = worker_for(scheduled, None, CardBot())
    worker.product_verifier = SimpleNamespace(get_product_preview=ask)
    await worker.process_due(HOUR)
    await worker.process_due(HOUR + timedelta(minutes=5))
    assert scheduled.status == ScheduledDealStatus.PUBLISHED and [c.current_price for c in cards] == [76.0]


@pytest.mark.asyncio
@pytest.mark.parametrize("price, status", [(76.0, "PUBLISHED"), (70.0, "PUBLISHED"), (83.0, "CANCELLED_PRICE")])
async def test_si_la_editan_al_ir_a_enviarla_el_siguiente_intento_parte_de_lo_programado(price, status, cards):
    scheduled = saved()
    worker, _ = worker_for(scheduled, amazon(76.0), CardBot())

    async def edited():
        scheduled.image_url = "https://images.test/otra.jpg"

    worker.repo.lock_schedule = edited
    await worker.process_due(HOUR)
    assert (scheduled.status, scheduled.offer_price, scheduled.telegram_text) == (
        ScheduledDealStatus.SCHEDULED, Decimal("70"), TEXT)

    worker, _ = worker_for(scheduled, amazon(price), CardBot())
    await worker.process_due(HOUR + timedelta(minutes=5))
    assert scheduled.status == ScheduledDealStatus[status]
    saving = "Ahorras 24 €" if price == 76 else "Ahorras 30 €"
    assert saving in scheduled.telegram_text and scheduled.deal.short_description == saving


OWN_TITLE = "Zumbador a mitad de precio, mínimo histórico por menos de 71 €"
OWN_TEXT = (
    f"🍄 {OWN_TITLE}\n\n🛒 https://www.amazon.es/dp/B0D9WH9WLD\n\n✏️Casi un 30 % de descuento. Se queda en 70. "
    "Ahorra 30 € con el cupón.\n\n#Hogar"
)


@pytest.mark.asyncio
@pytest.mark.parametrize("web_ready", [True, False])
@pytest.mark.parametrize("on_file", ["70", "60", "76"])
async def test_si_el_precio_no_cambia_todo_sale_como_lo_escribio_el_dueno(on_file, web_ready, cards, announced):
    """También si la revisión diaria le había puesto otro precio a la ficha."""
    scheduled = saved(text=OWN_TEXT, title=OWN_TITLE, web_ready=web_ready)
    deal, web = scheduled.deal, {"title": OWN_TITLE, "short_description": "Por menos de 71 €", "description": "**Mínimo histórico.**\nA 70."}
    vars(deal).update(web, current_price=Decimal(on_file))
    worker, bot = worker_for(scheduled, amazon(70.0), CardBot())
    await worker.process_due(HOUR)

    assert scheduled.status == ScheduledDealStatus.PUBLISHED and scheduled.cancellation_reason is None
    assert (scheduled.title, scheduled.telegram_text) == (OWN_TITLE, OWN_TEXT)
    assert {name: getattr(deal, name) for name in web} == web
    assert deal.current_price == Decimal("70") and bot.admin_messages == []
    [post] = [e for e in announced if isinstance(e, events.DealPostPublished)]
    assert post.text == OWN_TEXT


@pytest.mark.asyncio
async def test_si_la_ficha_ya_tenia_el_precio_nuevo_sus_textos_tambien_se_ponen_al_dia(cards):
    scheduled = saved()
    scheduled.deal.current_price, scheduled.deal.previous_price = Decimal("76"), Decimal("90")
    worker, _ = worker_for(scheduled, amazon(76.0), CardBot())
    await worker.process_due(HOUR)
    deal = scheduled.deal
    assert deal.short_description == "Ahorras 24 €" and "Se queda en 76 €." in deal.description
    assert (deal.previous_price, deal.offer_price) == (Decimal("100"), Decimal("76.00"))


@pytest.mark.asyncio
@pytest.mark.parametrize("link", ["https://amzn.to/abc", "https://www.amazon.es/dp/B0D9WH9WLD"])
@pytest.mark.parametrize("ending", ["#Hogar", "Más en https://buenchollotech.com"])
async def test_si_se_quita_la_frase_del_enlace_el_enlace_vuelve(link, ending, cards):
    text = f"🍄 Zumbador\n\n👉 Por menos de 70 € en {link}\n\n✏️Va de lujo.\n\n{ending}"
    scheduled = saved(text=text, affiliate_url="https://www.amazon.es/dp/B0D9WH9WLD")
    worker, _ = worker_for(scheduled, amazon(76.0), CardBot())
    await worker.process_due(HOUR)
    assert scheduled.telegram_text == (
        f"🍄 Zumbador\n\n🛒 https://www.amazon.es/dp/B0D9WH9WLD\n\n✏️Va de lujo.\n\n{ending}")


@pytest.mark.asyncio
async def test_si_el_chollo_se_esta_publicando_el_limite_sigue_contando_desde_el_principio(cards):
    async def busy(*args):
        raise publication_worker.TelegramPublicationInProgress()

    scheduled = saved()
    worker, _ = worker_for(scheduled, amazon(76.0), CardBot())
    worker._deliver = busy
    await worker.process_due(HOUR)
    assert scheduled.status == ScheduledDealStatus.SCHEDULED
    assert (scheduled.offer_price, scheduled.telegram_text) == (Decimal("70"), TEXT)

    worker, _ = worker_for(scheduled, amazon(83.0), CardBot())
    await worker.process_due(HOUR + timedelta(minutes=5))
    assert scheduled.status == ScheduledDealStatus.CANCELLED_PRICE


@pytest.mark.asyncio
async def test_lo_que_se_quita_del_texto_queda_en_el_panel_y_sin_avisar_a_admin(cards, caplog):
    scheduled = saved(text=TEXT.replace("Ahorras 30 €", "Por menos de 70 €"))
    worker, bot = worker_for(scheduled, amazon(76.0), CardBot())
    with caplog.at_level("INFO"):
        await worker.process_due(HOUR)
    assert scheduled.status == ScheduledDealStatus.PUBLISHED and bot.admin_messages == []
    assert "#Hogar" in scheduled.telegram_text and "70 €" not in scheduled.telegram_text
    for where in (scheduled.cancellation_reason, caplog.text):
        assert "«Por menos de 70 € y lo uso a diario.»" in where and "«Se queda en 70" not in where


@pytest.mark.asyncio
async def test_un_titulo_que_ya_no_es_verdad_no_sale_y_dice_por_que(cards, announced):
    scheduled = saved(title="Zumbador a mitad de precio")
    worker, bot = worker_for(scheduled, amazon(76.0), CardBot())
    await worker.process_due(HOUR)
    assert scheduled.status == ScheduledDealStatus.ERROR and "título" in scheduled.cancellation_reason
    assert announced == bot.cards == bot.posts == bot.admin_messages == []


@pytest.mark.asyncio
async def test_sin_precio_guardado_sale_con_el_de_amazon():
    scheduled = saved("0", None, 0, web_ready=False, text=TEXT.replace("Ahorras 30 € y lo", "Lo"))
    worker, bot = worker_for(scheduled, amazon(76.0))
    await worker.process_due(HOUR)
    assert scheduled.status == ScheduledDealStatus.PUBLISHED and "💶 Precio: 76,00 €" in bot.posts[0]["text"]


# ── Sin ASIN ─────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_de_un_enlace_de_amazon_se_saca_el_producto_y_se_comprueba(monkeypatch, cards):
    monkeypatch.setattr(publication_worker, "extract_asin_from_url", lambda url: "B0D9WH9WLD")
    scheduled = saved(web_ready=False, asin=None, affiliate_url="https://amzn.to/abc")
    worker, _ = worker_for(scheduled, amazon(76.0), CardBot())
    await worker.process_due(HOUR)
    assert scheduled.status == ScheduledDealStatus.PUBLISHED and scheduled.asin == "B0D9WH9WLD"
    assert cards[0].current_price == 76.0


@pytest.mark.asyncio
async def test_un_enlace_de_amazon_que_no_se_puede_comprobar_no_sale(monkeypatch, announced):
    monkeypatch.setattr(publication_worker, "extract_asin_from_url", lambda url: None)
    scheduled = saved(web_ready=False, asin=None, affiliate_url="https://amzn.to/abc")
    worker, bot = worker_for(scheduled, None, CardBot())
    await worker.process_due(HOUR)
    assert scheduled.status == ScheduledDealStatus.SCHEDULED  # puede ser un corte: se reintenta
    await worker.process_due(HOUR + timedelta(minutes=30))
    assert scheduled.status == ScheduledDealStatus.ERROR and "enlace" in scheduled.cancellation_reason
    assert announced == bot.cards == bot.posts == bot.admin_messages == []


@pytest.mark.asyncio
async def test_otra_tienda_sale_con_el_precio_que_escribio_el_dueno(cards):
    """Única excepción: no hay dónde consultarlo."""
    scheduled = saved(web_ready=False, asin=None, affiliate_url="https://www.coolmod.com/zumbador")
    worker, _ = worker_for(scheduled, None, CardBot())
    await worker.process_due(HOUR)
    assert scheduled.status == ScheduledDealStatus.PUBLISHED and scheduled.telegram_text == TEXT
    assert cards[0].current_price == 70.0
