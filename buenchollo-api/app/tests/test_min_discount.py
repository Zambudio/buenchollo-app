"""El mínimo del 10 % en lo manual: cálculo, tarjeta, panel y programación."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.core.discount import DiscountTooLow, ensure_discount, shown_discount
from app.modules.telegram.application.deal_card import DealCardData, card_is_applicable, discount_percentage
from app.modules.telegram.application.post_generator import price_lines
from app.tests.test_telegram_api import _override_settings, client  # noqa: F401


@pytest.mark.parametrize("price, previous, shown", [
    (619.90, 619.99, 0), (90.6, 100, 9), (90.5, 100, 10), (33.38, 36.99, 10), (Decimal("90"), Decimal("100"), 10),
    (100, 100, 0), (110, 100, 0),
])
def test_cuenta_el_porcentaje_que_se_ve(price, previous, shown):
    assert shown_discount(price, previous) == discount_percentage(price, previous) == shown
    if shown >= 10:
        ensure_discount(price, previous)
    else:
        with pytest.raises(DiscountTooLow, match=f"es del {shown} %"):
            ensure_discount(price, previous)


def test_sin_precio_anterior_pasa_y_no_anuncia_rebaja():
    ensure_discount(100, None)
    assert not card_is_applicable(DealCardData(current_price=100, previous_price=None, store="Amazon"))
    assert "Ahorro" not in price_lines(100, None, None)


def test_nunca_se_anuncia_un_cero_por_ciento():
    assert not card_is_applicable(DealCardData(current_price=619.90, previous_price=619.99, store="Amazon"))
    assert "Ahorro" not in price_lines(619.90, 619.99, 0)


@pytest.mark.parametrize("text", ["🍄 POCO", None])
def test_publicar_ahora_lo_rechaza_y_dice_el_porcentaje(client, monkeypatch, text):  # noqa: F811
    _override_settings(telegram_bot_token="tok", telegram_main_channel_id="-1001")
    monkeypatch.setattr("app.modules.telegram.api.router.TelegramBot", lambda token: None)  # si enviara, fallaría

    response = client.post("/v1/telegram/notify", json={
        "text": text, "title": "POCO", "current_price": 619.90, "previous_price": 619.99,
    })

    assert response.status_code == 400
    assert "es del 0 % y el mínimo es el 10 %" in response.json()["detail"]


class NoTouch:
    """Nada se guarda: cualquier uso falla."""


@pytest.mark.asyncio
async def test_programar_lo_rechaza_sin_guardar_nada():
    from app.modules.scheduled_deals.application.schedule_service import ScheduleService

    at = (datetime.now(timezone.utc) + timedelta(hours=2)).replace(minute=0, second=0, microsecond=0)
    with pytest.raises(DiscountTooLow):
        await ScheduleService(NoTouch(), NoTouch()).create({
            "title": "POCO", "offer_price": 619.90, "regular_price": 619.99, "affiliate_url": "https://a.es",
            "scheduled_at": at,
        }, "autor")
