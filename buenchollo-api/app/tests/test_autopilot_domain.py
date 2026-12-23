"""Reglas puras del publicador automático: filtros, identidad, ritmo y selección."""

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.modules.deal_autopilot.domain import rules as R
from app.modules.deal_autopilot.domain.brands import DEFAULT_BRANDS, BrandList, clean_brand_lines
from app.modules.deal_autopilot.domain.identity import ProductIndex, ProductRef, display_title, title_keys
from app.modules.deal_autopilot.domain.rhythm import (
    MADRID,
    RhythmPolicy,
    choose_interval,
    clashes_with_manual,
    goes_next,
    in_window,
    is_due,
    next_mark,
)
from app.modules.deal_autopilot.domain.selection import rank
from app.modules.deal_autopilot.domain.similar import Kind, product_types, same_brand
from app.modules.deal_autopilot.domain.targets import BY_KEY, TARGETS, next_batch

NOW = datetime(2026, 12, 23, 11, 0, tzinfo=timezone.utc)
BRANDS = BrandList.parse(DEFAULT_BRANDS)
RULES = R.Rules()
MONITOR = BY_KEY["monitor-gaming"]


def offer(**changes) -> R.Offer:
    base = R.Offer(
        asin="B0TEST0001", raw_title="LG UltraGear 27GS60F, Monitor Gaming 27\" Full HD, 180 Hz", brand="LG",
        price=99.0, previous_price=149.0, amazon_discount=34, basis_type="WAS_PRICE", image_url="https://m/x.jpg",
        in_stock=True, condition="New", sold_by_amazon=True,
    )
    return replace(base, **changes)


def problems(o, target=MONITOR, stats=None, seen=None):
    return R.problems_of(o, target, RULES, BRANDS, stats, NOW, seen)


# ── Filtros ──────────────────────────────────────────────────────────────────

def test_una_buena_oferta_pasa_todos_los_filtros():
    assert problems(offer()) == []


@pytest.mark.parametrize("price,previous,expected", [
    (50.0, 100.0, []),                    # 50 % justo: se admite
    (49.9, 100.0, [R.HIGH_DISCOUNT]),     # 50,1 %: no
    (24.99, 49.99, []),                   # 50,01 %: mitad de precio, se admite
    (109.99, 219.99, []),                 # 50,002 %
    (109.96, 220.10, []),                 # 50,04 %: redondeado es 50,0
    (49.95, 100.0, [R.HIGH_DISCOUNT]),    # 50,05 %: redondeado es 50,1
    (80.05, 100.0, [R.LOW_DISCOUNT]),     # 19,95 %: el mínimo no se redondea
    (80.0, 100.0, []),                    # 20 % justo
    (80.2, 100.0, [R.LOW_DISCOUNT]),
    (255.0, 300.0, []),                   # 15 % desde 300 €
    (254.0, 299.0, [R.LOW_DISCOUNT]),     # 15 % por debajo de 300 €: no llega
    (256.5, 300.0, [R.LOW_DISCOUNT]),
])
def test_descuento_minimo_y_maximo_con_precios_reales(price, previous, expected):
    assert problems(offer(price=price, previous_price=previous, amazon_discount=None)) == expected


def test_el_porcentaje_de_amazon_no_sustituye_al_calculado():
    # Amazon dice 35 %, los precios dicen 60 %: se descarta por los precios.
    found = problems(offer(price=40.0, previous_price=100.0, amazon_discount=35))
    assert found == [R.HIGH_DISCOUNT, R.INCONSISTENT]


def test_los_limites_se_cambian_en_los_ajustes():
    rules = R.Rules.from_settings(Settings(autopilot_max_discount=60, autopilot_min_discount=30))
    assert R.offer_problems(offer(price=45.0, previous_price=100.0, amazon_discount=None), rules, None, NOW) == []
    assert R.offer_problems(offer(price=75.0, previous_price=100.0, amazon_discount=None), rules, None, NOW) == [
        R.LOW_DISCOUNT]


@pytest.mark.parametrize("changes,reason", [
    ({"in_stock": False}, R.NO_STOCK),
    ({"price": None}, R.NO_PRICE),
    ({"previous_price": None}, R.NO_REFERENCE),
    ({"previous_price": 99.0}, R.NO_REFERENCE),
    ({"price": 8.0, "previous_price": 12.0, "amazon_discount": 33}, R.CHEAP),
    ({"image_url": ""}, R.NO_IMAGE),
    ({"condition": "Used"}, R.NOT_NEW),
    ({"sold_by_amazon": False}, R.NOT_AMAZON),
    ({"brand": "XYZBRANDLESS"}, R.UNKNOWN_BRAND),
    ({"brand": ""}, R.UNKNOWN_BRAND),
    ({"ends_at": NOW + timedelta(minutes=90)}, R.ENDS_SOON),
])
def test_cada_filtro_descarta_por_su_motivo(changes, reason):
    assert problems(offer(**changes)) == [reason]


def test_devuelve_todos_los_motivos_para_saber_cual_limita():
    assert set(problems(offer(brand="NADIE", in_stock=False, price=90.0, previous_price=100.0, amazon_discount=10))) == {
        R.NO_STOCK, R.LOW_DISCOUNT, R.UNKNOWN_BRAND}


@pytest.mark.parametrize("title", [
    "Funda para Samsung Galaxy S26, silicona", "Spigen Protector Pantalla para iPhone 17",
    "Philips Cabezales de recambio Sonicare, 4 unidades", "Cable USB C 2 m, 100 W",
    "HP 305 Cartucho de tinta negro", "Batería compatible con Dyson V8",
])
def test_accesorios_y_recambios_fuera(title):
    assert R.is_accessory(title)
    assert R.ACCESSORY in problems(offer(raw_title=title, brand="Philips"))


@pytest.mark.parametrize("title", [
    "Sony WH-1000XM5, auriculares con cancelación de ruido, estuche incluido", "roborock Q7 Max, robot aspirador",
    "Logitech MX Master 3S, ratón inalámbrico", "Epson EcoTank ET-2860, impresora", "Anker 737 Power Bank, 24000 mAh",
])
def test_productos_principales_dentro(title):
    assert not R.is_accessory(title)


def test_las_busquedas_de_accesorios_utiles_si_los_admiten():
    assert problems(offer(raw_title="Anker Cable USB C, 2 m", brand="Anker"), BY_KEY["cargador"]) == []


def test_historial_propio_detecta_precio_inflado_y_que_no_es_mejor():
    inflated = R.SeenPrices(days=6, maximum=105, span_days=20)
    assert problems(offer(), seen=inflated) == [R.INFLATED]
    cheaper = R.PriceStats(days=6, average=80, minimum=75, maximum=145, span_days=20)
    assert problems(offer(), stats=cheaper) == [R.NOT_BEST_PRICE]
    few = R.PriceStats(days=2, average=80, minimum=80, maximum=80, span_days=1)
    assert problems(offer(), stats=few) == []


def test_puntua_mas_la_marca_destacada_que_unos_puntos_de_descuento():
    known = offer(brand="Newskill", price=60.0, previous_price=100.0, amazon_discount=40)
    top = offer(brand="LG", price=70.0, previous_price=100.0, amazon_discount=30)
    assert R.score(top, MONITOR, BRANDS, None) > R.score(known, MONITOR, BRANDS, None)


# ── Marcas ───────────────────────────────────────────────────────────────────

def test_marcas_sin_distinguir_mayusculas_signos_ni_acentos():
    for name in ("logitech g", "LOGITECH G", "De’Longhi", "TP Link", "Kärcher", "RØDE", "Rode"):
        assert BRANDS.accepts(name), name
    assert BRANDS.is_top("sony") and not BRANDS.is_top("Newskill")
    assert not BRANDS.accepts("Son") and not BRANDS.accepts("Sonyx")


def test_la_lista_del_panel_se_limpia():
    assert clean_brand_lines(["  Sony* ", "sony", "", "***", "ASUS  ROG"]) == ["ASUS ROG", "Sony*"]


# ── Mismo producto ───────────────────────────────────────────────────────────

def ref(asin, title, brand="Sony", parent=None):
    return ProductRef(asin, parent, tuple(title_keys(brand, title)))


def test_mismo_producto_por_asin_padre_o_titulo_en_otro_color_o_talla():
    index = ProductIndex([ref("B000000001", "Sony WH-1000XM5, Auriculares, Negro", parent="B0PARENT01")])
    assert ref("B000000001", "Otro") in index
    assert ref("B000000002", "Título cambiado del todo 99", parent="B0PARENT01") in index
    assert ref("B000000003", "Sony WH-1000XM5 Azul, Auriculares inalámbricos") in index
    assert ref("B0PARENT01", "Página del producto padre 7") in index
    assert ref("B000000004", "Sony WH-1000XM6, Auriculares") not in index


def test_tallas_de_reloj_son_el_mismo_y_capacidades_no():
    index = ProductIndex([ref("B1", "Garmin Venu 3 45 mm Negro", "Garmin"), ref("B2", "Samsung 990 PRO 1 TB SSD", "Samsung")])
    assert ref("B3", "Garmin Venu 3 41mm Blanco", "Garmin") in index
    assert ref("B4", "Samsung 990 PRO 2TB SSD", "Samsung") not in index


def test_un_titulo_generico_no_bloquea_a_otros():
    assert title_keys("Sony", "Auriculares inalámbricos") == []


def test_titulo_corto_y_sin_cortar_palabras():
    assert display_title("ASUS TUF Gaming, VG27AQ1A, Monitor 27 pulgadas, IPS") == "ASUS TUF Gaming, VG27AQ1A"
    long = display_title("palabra " * 40)
    assert len(long) <= 120 and long.endswith("palabra…")


# ── Horario y ritmo ──────────────────────────────────────────────────────────

POLICY = RhythmPolicy()


@pytest.mark.parametrize("local,inside", [
    ((2026, 12, 23, 7, 59), False), ((2026, 12, 23, 8, 0), True), ((2026, 12, 23, 23, 59), True),
    ((2026, 12, 24, 0, 0), False),
    # Cambio de hora: 29-03-2026 (a verano) y 25-10-2026 (a invierno).
    ((2026, 3, 29, 7, 59), False), ((2026, 3, 29, 8, 0), True), ((2026, 3, 29, 23, 55), True),
    ((2026, 10, 25, 7, 59), False), ((2026, 10, 25, 8, 0), True), ((2026, 10, 25, 23, 55), True),
])
def test_ventana_de_8_a_24_en_hora_de_espana(local, inside):
    moment = datetime(*local, tzinfo=MADRID).astimezone(timezone.utc)
    assert in_window(moment, POLICY) is inside


def test_en_los_cambios_de_hora_el_utc_se_mueve_y_la_ventana_no():
    def opens(day):
        return next(h for h in range(24) if in_window(datetime(*day, h, 0, tzinfo=timezone.utc), POLICY))
    assert (opens((2026, 3, 28)), opens((2026, 3, 29))) == (7, 6)
    assert (opens((2026, 10, 24)), opens((2026, 10, 25))) == (6, 7)


def test_siguiente_marca_de_cinco_minutos():
    assert next_mark(NOW.replace(minute=1, second=3)) == NOW.replace(minute=5)
    assert next_mark(NOW.replace(minute=5)) == NOW.replace(minute=10)
    assert next_mark(NOW.replace(minute=56)) == NOW + timedelta(hours=1)


@pytest.mark.parametrize("families,current,expected", [
    ([], 60, 60), (["a"] * 7, 60, 60), (["a", "b"] * 4, 30, 30), (["a", "b"] * 4, 60, 60),
    (["a", "b"] * 5, 60, 30), (["a"] * 30, 60, 60), (list("abcd") * 5, 60, 15), (list("abcd") * 4, 15, 15),
    (list("abcd") * 4, 30, 30), (list("abc") * 9, 60, 30),
])
def test_ritmo_de_15_30_o_60_segun_los_chollos_buenos(families, current, expected):
    assert choose_interval(families, current, POLICY) == expected


def test_toca_segun_la_ultima_publicacion_manual_o_automatica():
    slot = NOW.replace(minute=15)
    assert is_due(slot, None, 60)
    assert is_due(slot, NOW + timedelta(seconds=40), 15)   # se registró 40 s después de su hora
    assert not is_due(slot, NOW + timedelta(minutes=5), 15)


def test_hueco_con_lo_manual():
    assert clashes_with_manual(NOW, [NOW + timedelta(minutes=10)], POLICY)
    assert clashes_with_manual(NOW, [NOW - timedelta(minutes=14)], POLICY)
    assert not clashes_with_manual(NOW, [NOW + timedelta(minutes=15)], POLICY)


# ── Variedad ─────────────────────────────────────────────────────────────────

def item(family, brand, score=0, types=()):
    return SimpleNamespace(family=family, score=score, kind=Kind(brand, frozenset(types)))


def test_no_repite_familia_ni_marca_seguidas_si_hay_alternativa():
    a, b, c = item("audio", "Sony", 90), item("pc", "Sony", 80), item("pc", "LG", 60)
    assert rank([a, b, c], [item("audio", "Sony")])[0] is c
    assert rank([a], [item("audio", "Sony")]) == [a]
    assert rank([a, b, c], [])[0] is a


def test_primero_se_evita_el_tipo_y_despues_la_familia_con_la_de_antes_y_la_de_despues():
    headphones = item("audio", "JBL", 90, ["auriculares-bluetooth"])
    speaker = item("audio", "Bose", 80, ["altavoces"])
    monitor = item("pc", "LG", 60, ["monitores"])
    queue, near = [headphones, speaker, monitor], item("audio", "Sony", types=["auriculares-bluetooth"])
    assert rank(queue, [near]) == rank(queue, [], near) == [monitor, speaker, headphones]
    # Otra familia no basta: los mismos auriculares pueden estar guardados en otra.
    elsewhere = item("gaming", "Sony", types=["auriculares-bluetooth"])
    assert rank(queue, [], elsewhere) == [speaker, monitor, headphones]
    # Repetir con las dos es peor que con una, y sin alternativa sale igual.
    assert rank([headphones, monitor], [near], item("pc", "HP", types=["monitores"]))[0] is headphones
    assert rank([headphones], [near], near) == [headphones]
    # Sin tipo conocido no se inventa: decide la familia.
    unknown = item("audio", "Sony")
    assert rank(queue, [], unknown)[0] is monitor


@pytest.mark.parametrize("minutes,interval,expected", [
    (15, 15, True), (29, 15, True),                        # la automática siguiente chocaría con ella
    (30, 15, False), (74, 60, True), (75, 60, False),      # ya cabe otra en medio
])
def test_manual_que_sale_justo_despues(minutes, interval, expected):
    assert goes_next(NOW + timedelta(minutes=minutes), NOW, interval, POLICY) is expected


def test_por_la_noche_la_siguiente_automatica_es_la_de_la_apertura():
    slot = datetime(2026, 12, 21, 23, 45, tzinfo=MADRID)
    opening = datetime(2026, 12, 22, 8, 0, tzinfo=MADRID)
    assert goes_next(opening + timedelta(minutes=14), slot, 15, POLICY)
    assert not goes_next(opening + timedelta(minutes=15), slot, 15, POLICY)


# ── Casi iguales ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("one,other,same", [
    ("Lenovo", "LENOVO", True), ("Logitech", "Logitech G", True), ("eufy", "eufy Security", True),
    ("Power A", "PowerA", True), ("HP", "HyperX", False), ("Trust", "GXTrust", False), ("Sony", "JBL", False),
    ("", "", False), (None, "Sony", False),
    ("WD", "Western Digital", True), ("WD_BLACK", "Western Digital", True), ("WD Black", "WD", True),
    ("POCO", "Xiaomi", True), ("Redmi", "POCO", True), ("Soundcore", "Anker", True), ("Anker Soundcore", "Soundcore", True),
    ("WD", "SanDisk", False), ("eufy", "Anker", False), ("Poco Loco", "Sony", False),
])
def test_misma_marca(one, other, same):
    assert same_brand(one, other) is same_brand(other, one) is same


def test_el_tipo_es_la_subcategoria_y_si_no_dice_nada_no_se_inventa():
    assert product_types("monitores") == {"monitores"}
    assert product_types("auriculares") == product_types("auriculares-bluetooth")
    assert product_types(None) == product_types("varios-y175") == product_types("accesorios-5rl7") == frozenset()
    # La web guarda aspiradores y robots en «Varios»: ahí manda lo que se buscó.
    assert product_types("varios-hh4f", "robot-aspirador") == {"robot-aspirador"}
    assert product_types("varios-hh4f", "aspirador") == {"aspirador"}
    # La IA la puso en otra categoría: valen las dos.
    assert product_types("tablets", "smartphone") == {"tablets", "smartphones-list"}


@pytest.mark.parametrize("hours", [-1, 721, 10**11])
def test_las_horas_de_casi_iguales_tienen_limites(hours):
    with pytest.raises(ValidationError):
        Settings(autopilot_similar_hours=hours)
    assert [Settings(autopilot_similar_hours=h).autopilot_similar_hours for h in (0, 720)] == [0, 720]


def test_casi_iguales_es_misma_marca_y_mismo_tipo():
    monitor = Kind("Lenovo", product_types("monitores"))
    assert monitor.like(Kind("lenovo", product_types(None, "monitor-4k")))
    assert not monitor.like(Kind("MSI", monitor.types)) and not monitor.like(Kind("Lenovo", product_types("tablets")))
    assert not Kind("Lenovo", frozenset()).like(Kind("Lenovo", frozenset()))
    assert not Kind(None, monitor.types).like(Kind(None, monitor.types))


# ── Búsquedas ────────────────────────────────────────────────────────────────

def test_la_rotacion_pasa_por_todas_las_busquedas_sin_repetir():
    assert len(BY_KEY) == len(TARGETS)
    cursor, seen = 0, []
    for _ in range(len(TARGETS) // 6):
        batch, cursor = next_batch(cursor, 6)
        seen += [t.key for t in batch]
    assert len(set(seen)) == len(seen) == len(TARGETS) and cursor == 0


# ── Ajustes sacados de la muestra real de Amazon ─────────────────────────────

def test_un_titulo_sin_traducir_no_se_publica():
    assert problems(offer(raw_title="Logitech Ergo M575S Souris trackball Sans Fil", brand="Logitech")) == [
        R.FOREIGN_TITLE
    ]


@pytest.mark.parametrize("title", [
    "Thermalright TR Peerless Assassin 120 Digital ARGB Black CPU Cooler",
    "Logitech G G305 Lightspeed Ratón Gaming Inalámbrico",
    "Assassin's Creed Black Flag Resynced Standard Edition (PS5)",
])
def test_los_nombres_en_ingles_si_valen(title):
    assert not R.is_foreign(title)


@pytest.mark.parametrize("brand", ["CMF BY NOTHING", "Royal Kludge", "RK ROYAL KLUDGE", "NOX XTREME PRODUCTS", "Imou"])
def test_marcas_reconocidas_que_faltaban(brand):
    assert BRANDS.accepts(brand)


def test_un_titulo_cortado_dentro_de_un_parentesis_lo_cierra():
    raw = "The Crew Motorfest (Nintendo Switch 2, código de descarga)"
    assert display_title(raw) == "The Crew Motorfest (Nintendo Switch 2)"


# ── Qué es el precio anterior ────────────────────────────────────────────────

@pytest.mark.parametrize("days,span,maximum,inflated", [
    (3, 14, 126.64, True),    # nunca a menos de un 15 % de 149 € (126,65 €)
    (3, 14, 126.65, True),    # justo un 15 %: es lo que ya baja la propia oferta
    (3, 14, 126.66, False),   # se ha visto cerca
    (3, 13, 90.0, False),     # menos de 14 días: no se descarta
    (2, 30, 90.0, False),     # visto solo dos días
])
def test_inflado_solo_con_dos_semanas_de_historial_y_nunca_cerca(days, span, maximum, inflated):
    found = problems(offer(), seen=R.SeenPrices(days=days, maximum=maximum, span_days=span))
    assert (R.INFLATED in found) is inflated


@pytest.mark.parametrize("basis,maximum,expected", [
    ("LIST_PRICE", None, "amazon_list_price"),
    ("", None, "amazon_list_price"),  # sin dato, recomendado
    ("WAS_PRICE", None, "amazon_was_price"),
    ("LIST_PRICE", 149.0, "own_price_history"),
    ("LIST_PRICE", 148.0, "amazon_list_price"),  # cerca no es verlo
])
def test_antes_solo_si_consta_que_se_cobro(basis, maximum, expected):
    seen = None if maximum is None else R.SeenPrices(days=1, maximum=maximum, span_days=1)
    assert R.reference_type(offer(basis_type=basis), seen) == expected


@pytest.mark.parametrize("cents", range(1180, 1400, 20))
def test_el_limite_de_inflado_no_depende_del_redondeo_binario(cents):
    reference, limit = cents / 100, cents * 85 // 100 / 100
    seen = [R.SeenPrices(days=3, maximum=round(limit + extra, 2), span_days=14) for extra in (0, 0.01)]
    assert [R.is_inflated(reference, R.Rules(), s) for s in seen] == [True, False]


# ── Unidades de un pack ──────────────────────────────────────────────────────

@pytest.mark.parametrize("raw,title", [
    ("Amazon eero 6+ Router, Paquete de 3 | Wifi de malla, Ethernet de 1 Gb/s", "Amazon eero 6+ Router, pack de 3"),
    ("TP-Link Tapo C200 (2-Pack), Cámara WiFi", "TP-Link Tapo C200 (2-Pack)"),
    ("Pack de 2 Echo Dot, Altavoz inteligente", "Pack de 2 Echo Dot"),
    ("Cámara de vigilancia exterior Tapo, Pack de 2 | Incluye 4 unidades de tornillos, 6 uds", "Cámara de vigilancia exterior Tapo, pack de 2"),
    ("Mercusys Halo H3600BE(2-Pack)-Sistema WiFi 7 Mesh, BE3600", "Mercusys Halo H3600BE(2-Pack)-Sistema WiFi 7 Mesh"),
    ("Philips Hue Bombilla E27 White, Pack de dos | Luz blanca", "Philips Hue Bombilla E27 White, pack de 2"),
])
def test_el_titulo_corto_dice_las_unidades_del_pack(raw, title):
    assert display_title(raw) == title


@pytest.mark.parametrize("raw", [
    "Toy Story: Retro Roundup! + Toy Story 3 Complete Edition Double Pack - Switch 2",
    "Nintendo Switch 2 Pack Mario Kart World",
    "Logitech G Saitek Paquete de Equipo Pesado | Volante 900 Grados",
    "Suscripción Antivirus Hogar Premium, Pack de 12 meses",
    "Amazon eero 6 Router | Wifi de malla, Cobertura de hasta 140 m²",
    "Ratón inalámbrico Logitech M185, Paquete de 1",
    # Reales: la cantidad es de otra cosa, o no se sabe de qué es.
    "LastRound Kit – Set de iniciación de discos desmaquillantes reutilizables: estuche de viaje, 2 recambios (21 unidades en total) y bolsa",
    "Solpex - Luces solares para exteriores, paquete de 10 luces solares de suelo, IP65",
    # De la revisión de la PR #209.
    "Controlador Philips Hue Bridge, hasta 50 unidades",
    "TP-Link Tapo H200 Hub inteligente, admite 64 unidades, WiFi",
    "Synology DS224+ Servidor NAS, 2 unidades de disco, 2 GB RAM",
    "Synology DS224+ Servidor NAS, 2 unidades",
    "Philips OneBlade Pro 360, afeitadora eléctrica, pack de 3 cuchillas de recambio",
    "Oral-B iO 3 Cepillo eléctrico, incluye pack de 4 cabezales",
    "Robot aspirador Roborock Q7, 4 uds de mopas de recambio",
    "Robot aspirador Roborock Q7, mopas de recambio, pack de 4",
    "Oral-B iO 3 Cepillo eléctrico con cabezales, pack de 4",
    "Oral-B iO 3 Cepillo eléctrico + cabezales, pack de 4",
    "Cámara Tapo C200 WiFi, Pack de 2, Pack de 3",
])
def test_sin_un_dato_seguro_no_se_inventan_unidades(raw):
    assert "pack de" not in display_title(raw)


def test_las_unidades_caben_siempre_y_no_cambian_que_producto_es():
    long = display_title("palabra " * 40 + ", Pack de 3")
    assert len(long) <= 120 and long.endswith("…, pack de 3")
    assert title_keys("Amazon", "Amazon eero 6+ Router, Paquete de 3 | Wifi") == title_keys("Amazon", "Amazon eero 6+ Router, pack de 3")
