"""Los textos del dueño cuando el precio de una programada cambia antes de salir."""

from decimal import Decimal

import pytest

from app.modules.scheduled_deals.application.repricing import (
    PriceInTitle,
    Quote,
    telegram_text,
    title_text,
    web_text,
)

OLD = Quote(Decimal("70"), Decimal("100"), 30)
UP = Quote(Decimal("76"), Decimal("100"), 24)
DOWN = Quote(Decimal("64.50"), Decimal("100"), 36)


@pytest.mark.parametrize("update", [telegram_text, web_text])
@pytest.mark.parametrize("before, after", [
    ("Se queda en 70 €", "Se queda en 76 €"),
    ("Por 70,00 €, con envío gratis", "Por 76 €, con envío gratis"),
    ("Ahora por 70€ y antes 100 €", "Ahora por 76€ y antes 100 €"),
    ("Ahorras 30 €", "Ahorras 24 €"),
    ("Son 30 euros menos", "Son 24 euros menos"),
    ("Un 30 % de descuento", "Un 24 % de descuento"),
    ("-30% en Amazon", "-24% en Amazon"),
    ("Rebajado un 30 por ciento", "Rebajado un 24 por ciento"),
])
def test_una_cifra_clara_se_pone_al_dia(update, before, after):
    assert update(before, OLD, UP) == (after, [])


def test_con_miles_y_centimos():
    old, new = Quote(Decimal("1299"), Decimal("1400"), 7), Quote(Decimal("1249.99"), Decimal("1400"), 11)
    assert telegram_text("Por 1.299 €", old, new) == ("Por 1.249,99 €", [])
    assert telegram_text("Ahorras 101 €", old, new) == ("Ahorras 150,01 €", [])


@pytest.mark.parametrize("phrase", [
    "Baja 30", "Treinta por ciento menos", "A 70,- €", "Por €70", "Se queda en 70", "**70** €", "70'00 €", "A 70 pavos",
    "Setenta euros", "Precio mínimo histórico", "A mitad de precio", "Más barato que nunca", "Por menos de 70 €",
    "Por 69 €", "Casi un 30 % de descuento", "Con cupón se queda en 65 €", "Un 40 % de descuento", "70 € al mes",
    "Más de 30 € de ahorro", "Ahorra 30 € con el cupón", "Hasta 30 € de ahorro",
])
def test_lo_dudoso_se_quita_y_se_devuelve(phrase):
    """Nunca sale un dato que puede ser falso, y el resto de lo escrito se queda."""
    text, removed = telegram_text(f"🍄 Zumbador\n\n🛒 https://x.es/70\n\n✏️Lo uso a diario. {phrase}. Va de lujo.\n\n#Hogar", OLD, UP)

    assert text == "🍄 Zumbador\n\n🛒 https://x.es/70\n\n✏️Lo uso a diario. Va de lujo.\n\n#Hogar"
    assert removed == [f"{phrase}."]


def test_una_linea_que_se_queda_vacia_no_deja_hueco():
    assert telegram_text("🍄 Zumbador\n\n✏️A mitad de precio\n\n#Hogar", OLD, UP) == (
        "🍄 Zumbador\n\n#Hogar", ["A mitad de precio"])


@pytest.mark.parametrize("update", [telegram_text, web_text])
@pytest.mark.parametrize("text", [
    "Pantalla de 55 pulgadas y 170 Hz", "Batería de 7000 mAh 🔋", "Cargador de 30 W", "Muy buena relación calidad-precio",
    "Algodón 100 %", "🚚 Envío gratis desde 20 €", "https://x.es/oferta-70-€",
])
def test_lo_que_no_habla_de_la_oferta_no_se_toca(update, text):
    assert update(text, OLD, UP) == (text, [])


@pytest.mark.parametrize("text", [
    "Precisión de 0,1 mm", "Consumo mínimo en reposo", "Batería de 30 horas", "Reduce el ruido un 30 %", "Vale para todo",
])
def test_en_la_web_solo_se_quita_lo_que_cita_la_oferta(text):
    assert web_text(text, OLD, UP) == (text, [])


def test_si_baja_lo_dicho_de_un_precio_bajo_sigue_siendo_verdad():
    assert telegram_text("Mínimo histórico", OLD, DOWN) == ("Mínimo histórico", [])
    assert telegram_text("Mínimo histórico", OLD, UP)[1] == ["Mínimo histórico"]


def test_si_el_precio_y_el_ahorro_coinciden_manda_lo_que_dice_la_frase():
    old, new = Quote(Decimal("50"), Decimal("100"), 50), Quote(Decimal("55"), Decimal("100"), 45)
    assert telegram_text("Por 50 €", old, new)[0] == "Por 55 €"
    assert telegram_text("Ahorras 50 €", old, new)[0] == "Ahorras 45 €"


def test_las_lineas_de_precio_se_quitan_sin_contarlas_como_texto_del_dueno():
    """Van en la tarjeta y, si no sale, se vuelven a escribir al día."""
    assert telegram_text("🍄 Zumbador\n\n💶 Precio: 70,00 €\n💰 Ahorro: 30 €\n\n#Hogar", OLD, UP) == (
        "🍄 Zumbador\n\n#Hogar", [])


def test_programada_sin_precio_solo_conserva_el_verdadero():
    nothing = Quote(Decimal("0"), None, 0)
    assert telegram_text("Por 76 €", nothing, UP) == ("Por 76 €", [])
    assert telegram_text("Por 70 €", nothing, UP) == ("", ["Por 70 €"])


def test_el_titulo_se_pone_al_dia_y_nunca_se_recorta():
    assert title_text("Zumbador por 70 €", OLD, UP) == "Zumbador por 76 €"
    assert title_text("iPhone 30 Pro de 70 pulgadas", OLD, UP) == "iPhone 30 Pro de 70 pulgadas"
    for title in ("Zumbador a mitad de precio", "Zumbador por menos de 70 €"):
        with pytest.raises(PriceInTitle):
            title_text(title, OLD, UP)
        with pytest.raises(PriceInTitle):
            telegram_text(f"🍄 {title}\n\nLo uso a diario", OLD, UP)
