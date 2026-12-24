"""Qué textos de la ficha se cambian cuando el chollo vuelve (ADR-033): solo los que
citan un precio, un descuento o un cupón que ya no valen."""

from decimal import Decimal

import pytest

from app.modules.deal_autopilot.domain.ficha_text import quotes_offer

PRICES = (Decimal("70.00"), Decimal("100.00"))

KEPT = """
Muy buena relación calidad-precio
Batería de 30 horas y 100 % algodón
Reduce el ruido un 70 %
Cubre el 99 % de sRGB
Ahorra hasta un 30 % de energía
Ahorra espacio en la mesa
Consumo mínimo en reposo
Modo de ahorro de batería
El modelo 70 pulgadas vale para salones grandes
Ideal para gente que busca algo barato y sencillo
Tiene 100 modos y 30 niveles
Precisión de 0,1 mm
Precio ajustado para lo que ofrece
Graba a la mitad de velocidad
Compatible con código QR
Baja latencia de 30 ms
Auriculares X100 con 70 mm de diafragma
Altavoz Pro Max
Con mando y pilas incluidas
Algodón 100 % que ahorra lavados
Ahorra un 30 % en consumo de agua
Un 30 % de ahorro de energía
Por 70 horas de música
Ahora 100 % reciclado
Humedad del 20-30 % de media
Resiste 70 lavados. Ahora en negro
""".strip().splitlines()

CHANGED = """
Se queda en 70,00 €
Ahora por 69,99€
Cuesta 70 euros
Se queda en 70
Baja a 70 con envío gratis
Antes 100, ahora 70
Con un 30 % de descuento
Un 30% más barato
Descuento del 30 %
Rebajado un 30 por ciento
Ahorra un 30 %
Ahorras 30 €
-30 %
Aplica el cupón de la página
Usa AHORRA10 al pagar
Código promocional en la ficha
Mínimo histórico
A mitad de precio
Su mejor precio hasta la fecha
Nunca ha estado tan barato
MÍNIMO HISTÓRICO
Precio: 70
Por 70 te lo llevas
Rebaja del 30 % en Amazon
Ahorra un 30 % en esta compra
""".strip().splitlines()


@pytest.mark.parametrize("text", KEPT)
def test_se_conserva(text):
    assert not quotes_offer(text, prices=PRICES, coupon="AHORRA10")


@pytest.mark.parametrize("text", CHANGED)
def test_se_cambia(text):
    assert quotes_offer(text, prices=PRICES, coupon="AHORRA10")


@pytest.mark.parametrize("text,old", [
    ("Se queda en 69,99", True), ("Se queda en 70", True), ("Se queda en 69", True), ("Se queda en 71", False),
    ("Cuesta 1.299", True), ("Cuesta 1299", True), ("Cuesta 12999", False), ("https://ejemplo.es/oferta-por-70-€", False),
])
def test_los_precios_sin_simbolo_tambien_redondeados(text, old):
    assert quotes_offer(text, prices=(Decimal("69.99"), Decimal("1299")), coupon=None) is old


def test_el_codigo_solo_cuenta_como_palabra_suelta():
    assert quotes_offer("Con sony20 en la cesta", prices=(), coupon="SONY20")
    assert not quotes_offer("Modelo XSONY200", prices=(), coupon="SONY20")
    assert not quotes_offer("Usa AHORRA10 al pagar", prices=(), coupon=" ")
