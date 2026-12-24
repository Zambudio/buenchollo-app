"""«PVP recomendado» frente a «antes» en todas las salidas, y lo manual sin tocar."""

import io
from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest
from PIL import Image

from app.modules.catalog.domain.offer_rules import Observation
from app.modules.emails.application.rendering import EmailBranding, build_digest_deal, render_alert_digest
from app.modules.scheduled_tasks.application.price_check_handler import PriceCheckHandler
from app.modules.telegram.api.router import _notify_card_data
from app.modules.telegram.api.schemas import TelegramNotifyRequest
from app.modules.telegram.application import deal_card, weekly_collage
from app.modules.telegram.application.deal_card import DealCardData, build_deal_card
from app.modules.telegram.application.deal_photo import card_data, deal_card_data
from app.modules.telegram.application.post_generator import price_lines
from app.modules.telegram.application.publications import with_current_price
from app.modules.telegram.application.weekly_digest import _deal_block, collage_items

NOW = datetime(2026, 12, 23, tzinfo=timezone.utc)


def deal(reference=None, **changes):
    values = dict(
        title="Producto X", slug="x", current_price=Decimal("75"), previous_price=Decimal("100"), discount_percentage=25,
        savings_amount=Decimal("25"), affiliate_url="https://a/b", price_reference_type=reference, expires_at=None,
        store=SimpleNamespace(name="Amazon"), last_price_check_at=None, image_url=None,
    )
    return SimpleNamespace(**{**values, **changes})


def _photo(size):
    out = io.BytesIO()
    Image.new("RGB", size, (0, 0, 0)).save(out, format="PNG")
    return out.getvalue()


def _words(monkeypatch, data):
    """Lo que escribe la tarjeta."""
    drawn = []
    monkeypatch.setattr(deal_card, "_draw_spaced", lambda draw, x, y, text, *a: drawn.append(text) or x)
    original = deal_card.ImageDraw.ImageDraw.text
    monkeypatch.setattr(deal_card.ImageDraw.ImageDraw, "text",
                        lambda self, xy, text, *a, **k: (drawn.append(text), original(self, xy, text, *a, **k)))
    assert build_deal_card(data, _photo((400, 400)))
    return drawn


def test_tarjeta_recomendado(monkeypatch):
    words = _words(monkeypatch, card_data(75, 100, "Amazon", 25, recommended=True, clear_badge=True))
    assert {"-25%", "PVP RECOMENDADO", "Ahorras 25 €"} <= set(words)
    assert not any("sobre" in w or "menos que" in w for w in words)
    assert "ANTES" not in words


@pytest.mark.parametrize("current,previous", [(75, 100), (1299, 1399), (1064.44, 2299), (87654.33, 99999.99)])
def test_la_etiqueta_del_ahorro_es_identica_a_la_manual(current, previous):
    """Mismo texto, tamaño y sitio: píxel a píxel, con importes cortos y largos."""
    def savings(recommended):
        data = card_data(current, previous, "Amazon", 25, recommended=recommended)
        product = Image.new("RGBA", (400, 400), (255, 255, 255, 255))
        return deal_card._compose(data, product, 25, previous - current).crop((760, 480, 1200, 800)).tobytes()
    assert savings(True) == savings(False)


@pytest.mark.parametrize("reference", [None, "rrp", "manual_verified", "amazon_was_price", "own_price_history"])
def test_tarjeta_de_lo_demas_como_siempre(monkeypatch, reference):
    data = deal_card_data(deal(reference))
    assert data == DealCardData(75.0, 100.0, "Amazon", 25)
    words = _words(monkeypatch, data)
    assert {"ANTES", "Ahorras 25 €"} <= set(words) and not any("PVP" in w for w in words)


@pytest.mark.parametrize("size", [(400, 800), (800, 800), (900, 300)])
@pytest.mark.parametrize("recommended", [True, False])
def test_la_insignia_no_tapa_el_producto_en_lo_automatico(size, recommended):
    card = Image.open(io.BytesIO(build_deal_card(
        card_data(75, 100, "Amazon", 25, recommended=recommended, clear_badge=True), _photo(size))))
    dark = [y for y in range(32, 768) if max(card.getpixel((380, y))) < 60]
    assert 56 + 84 < min(dark) and max(dark) < 768


@pytest.mark.parametrize("percent", [5, 25, 43])
def test_la_insignia_automatica_es_identica_a_la_manual(percent):
    """Mismo texto, tamaño y sitio: píxel a píxel, con su sombra."""
    def badge(**automatic):
        data = card_data(75, 100, "Amazon", percent, **automatic)
        product = Image.new("RGBA", (400, 400), (255, 255, 255, 255))
        return deal_card._compose(data, product, percent, 25).crop((32, 32, 400, 240)).tobytes()
    assert badge(recommended=True, clear_badge=True) == badge(clear_badge=True) == badge()


def test_texto_con_precio():
    assert price_lines(75, 100, 25) == "💶 Precio: 75,00 € (antes 100,00 €)\n💰 Ahorro: 25,00 € | -25 %\n\n"
    text = price_lines(75, 100, 25, recommended=True)
    assert text == "💶 Precio: 75,00 € (PVP recomendado: 100,00 €)\n💰 25,00 € menos que el PVP | -25 %\n\n"
    for reference, expected in (("amazon_list_price", "PVP recomendado"), (None, "antes")):
        [again] = with_current_price([SimpleNamespace(text="🍄 T\n\n💶 Precio: 1 €\n")], deal(reference), NOW)
        assert expected in again


def test_resumen_semanal():
    assert "-25 % | antes: 100,00 €" in _deal_block(1, deal(), "https://b")
    assert "-25 % | PVP: 100,00 €" in _deal_block(1, deal("amazon_list_price"), "https://b")


def test_la_imagen_semanal_lleva_solo_el_porcentaje(monkeypatch):
    monkeypatch.setattr(weekly_collage, "_product_image", lambda *_: None)
    words = []
    draw = weekly_collage._text_center
    monkeypatch.setattr(weekly_collage, "_text_center", lambda d, at, text, *rest: words.append(text) or draw(d, at, text, *rest))
    weekly_collage.build_collage(collage_items([deal("amazon_list_price"), deal()], lambda url: None), "Top", "")
    chips = [word for word in words if word.startswith("-")]
    assert chips == ["-25 %", "-25 %"]


def test_correo_de_alertas_no_suma_el_pvp_como_ahorro():
    def mail(recommended):
        item = build_digest_deal(
            branding=EmailBranding(), title="X", slug="x", image_url=None, current_price=75, previous_price=100,
            discount_percentage=25, store_name="Amazon", short_description=None, expires_at=None, asin=None,
            show_price_history=False, alert_names=(), recommended=recommended,
        )
        return render_alert_digest(EmailBranding(), name=None, digest_date=NOW.date(), deals=[item],
                                   unsubscribe_url="https://u")
    normal, recommended = mail(False), mail(True)
    assert "(antes 100" in normal.text and "ahorras" in normal.html
    assert "(PVP recomendado: 100" in recommended.text and "PVP recomendado" in recommended.html
    assert "ahorras" not in recommended.html and "antes" not in recommended.text


def test_republicar_desde_el_panel_respeta_el_tipo_si_es_el_mismo_precio():
    saved = deal("amazon_list_price")
    def data(previous):
        payload = TelegramNotifyRequest(text="x", current_price=75, previous_price=previous)
        return _notify_card_data(payload, saved)
    assert data(100).recommended and not data(120).recommended
    assert not _notify_card_data(TelegramNotifyRequest(text="x", current_price=75, previous_price=100), deal()).recommended


@pytest.mark.parametrize("current,reference,basis,expected", [
    (None, "120", "LIST_PRICE", None),  # manual: nunca se toca
    ("rrp", "120", "LIST_PRICE", "rrp"),
    ("own_price_history", "100", "LIST_PRICE", "own_price_history"),
    ("own_price_history", "120", "LIST_PRICE", "amazon_list_price"),
    ("amazon_was_price", "100", "", "amazon_was_price"),
    ("amazon_was_price", "100", "LIST_PRICE", "amazon_list_price"),
    ("amazon_list_price", "90", "WAS_PRICE", "amazon_was_price"),
])
def test_la_revision_diaria_actualiza_el_tipo_con_el_precio(current, reference, basis, expected):
    saved = deal(current)
    listing = SimpleNamespace()
    observation = Observation(True, True, Decimal("75"), Decimal(reference), 25, basis)
    PriceCheckHandler._write_observation(
        SimpleNamespace(observation=observation, listing=listing, deal=saved),
        SimpleNamespace(availability="available", unavailable_since=None), NOW,
    )
    assert saved.price_reference_type == expected and saved.previous_price == Decimal(reference)
