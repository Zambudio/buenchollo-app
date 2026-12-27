"""Nombre y motivo de cada producto: identifican lo que se enlaza y se escriben bien.

Casos reales del artículo «Mejores Monitores Gaming de 27" y 240Hz» (2026-12-27)
y de los productos que había en la cola ese día."""

from types import SimpleNamespace

import pytest

from app.modules.blog_autopublish.domain.article import parse_article, tidy_reason
from app.modules.blog_autopublish.domain.editor_doc import ProductAssets, build_document
from app.modules.blog_autopublish.domain.matching import complete_model, names_only_known_codes, use_full_name
from app.modules.blog_autopublish.domain.ports import ProductFacts
from app.modules.blog_autopublish.domain.pruning import short_name
from app.modules.blog_autopublish.infrastructure.amazon_catalog import AmazonCatalog
from app.modules.blog_autopublish.infrastructure.openai_assistant import OpenAIEditorialAssistant
from app.modules.products.domain.entities import ProductPreview
from app.modules.products.infrastructure.amazon_client import RESOURCES, AmazonProductClient

HP_TITLE = "HyperX OMEN Monitor gaming 27q, 27'', QHD, 240 Hz, 1 ms GtG, Nvidia G-sync | IPS, 99% sRGB"
SUPERLIGHT_TITLE = "Logitech G PRO X SUPERLIGHT 2 Ratón Gaming Inalámbrico"
ASUS_TITLE = 'ASUS ROG Strix XG27AQDMES - Monitor Gaming QD-OLED 240Hz de 27" | 1440p, 240 Hz'


def _product(heading):
    article = parse_article(f"# Mejores cosas\n\n### {heading}\n\nTexto.\n\n**Ventajas:**\n\n- Una.\n")
    return article.products[0]


# ── paréntesis final ─────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("heading", "name", "reason"),
    [
        ("LG 27GR95QE-B (el salto a OLED)", "LG 27GR95QE-B", "el salto a OLED"),
        ("MSI MAG 272F X24 (la puerta de entrada)", "MSI MAG 272F X24", "la puerta de entrada"),
        ("SIHOO Doro C300 (la más equilibrada)", "SIHOO Doro C300", "la más equilibrada"),
        ("Hbada E3 Pro 2026 (gama alta)", "Hbada E3 Pro 2026", "gama alta"),
        ("Netatmo Pro (Para exigentes)", "Netatmo Pro", "para exigentes"),
        # Ya trae motivo: el paréntesis sobra en el nombre y manda el motivo escrito.
        ("Razer Viper V3 (la ligera): para competir", "Razer Viper V3", "para competir"),
    ],
)
def test_un_parentesis_final_que_opina_es_el_motivo(heading, name, reason):
    product = _product(heading)
    assert (product.name, product.reason) == (name, reason)


@pytest.mark.parametrize(
    "name",
    [
        "Ray-Ban Meta (Gen 2)",
        "Meta Glasses (sin Ray-Ban)",
        "Govee (RGBWW / serie A19)",
        "TP-Link Tapo (L510E / L530E)",
        'LG UltraWide 29" Full HD (gama 29WQ500 / 29U511A)',
        'Samsung Odyssey OLED G95SC (49")',
        "Samsung 990 Pro (PCIe 4.0)",
        "Crucial X9 (2 TB)",
        "Garmin Venu 3 (talla S)",
        "Echo Dot (5.ª generación)",
        "Echo Show 8 (la de 2025)",
        "Kindle Paperwhite (la versión infantil)",
        # Sin el paréntesis solo quedaría la marca, que vale para cualquier producto suyo.
        "SONGMICS (gama de entrada)",
    ],
)
def test_un_parentesis_que_identifica_el_modelo_se_queda(name):
    product = _product(name)
    assert (product.name, product.reason) == (name, None)


def test_modelo_entre_parentesis_y_motivo_detras():
    product = _product("Sonos Beam (Gen 2): la compacta para quien no quiere cables")
    assert (product.name, product.reason) == ("Sonos Beam (Gen 2)", "la compacta para quien no quiere cables")


def test_parentesis_dentro_del_motivo():
    product = _product("NuPhy Air75 V2: el más bonito (el que menos se nota en la mochila)")
    assert product.name == "NuPhy Air75 V2"
    assert product.reason == "el más bonito (el que menos se nota en la mochila)"


@pytest.mark.parametrize(
    "names",
    [
        ("Xbox Series (la digital)", "Xbox Series (la de disco)"),
        ("Echo Show (el negro)", "Echo Show (el blanco)"),
        ("Echo Show", "Echo Show (el negro)"),
    ],
)
def test_el_parentesis_se_queda_si_dos_productos_acabarian_con_el_mismo_nombre(names):
    sections = "".join(f"### {name}\n\nTexto.\n\n**Ventajas:**\n\n- Una.\n\n" for name in names)
    products = parse_article(f"# Mejores cosas\n\n{sections}").products
    assert [(p.name, p.reason) for p in products] == [(name, None) for name in names]


# ── siglas ───────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("qhd fluido para jugar competitivo", "QHD fluido para jugar competitivo"),
        ("QHD fluido", "QHD fluido"),
        ("El salto a qd-oled", "el salto a QD-OLED"),
        ("panel ips con usb-c", "panel IPS con USB-C"),
        ("Matter y control local", "Matter y control local"),
        ("WiFi sin cortes", "WiFi sin cortes"),
        ("la que va sobrada", "la que va sobrada"),
        ("El más completo", "el más completo"),
        ("A buen precio", "a buen precio"),
    ],
)
def test_el_motivo_empieza_en_minuscula_y_respeta_las_siglas(raw, expected):
    assert tidy_reason(raw) == expected


def test_siglas_en_el_titulo_y_en_la_tabla():
    article = parse_article(
        "# Mejores monitores\n\nIntro.\n\n"
        "### HP Uno: QHD fluido\n\nA.\n\n**Ventajas:**\n\n- X.\n\n"
        "### LG Dos: oled para cine\n\nB.\n\n**Ventajas:**\n\n- Y.\n"
    )
    link = "https://www.amazon.es/dp/B000000000?tag=test-21"
    document = str(build_document(article, {p.name: ProductAssets(affiliate_url=link) for p in article.products}))
    assert "'HP Uno: QHD fluido'" in document and "'QHD fluido'" in document
    assert "'LG Dos: OLED para cine'" in document and "'OLED para cine'" in document


def test_el_motivo_de_la_ia_respeta_las_siglas(monkeypatch):
    assistant = OpenAIEditorialAssistant("test")
    monkeypatch.setattr(assistant, "_ask", lambda *a, **k: {"reason": "QHD fluido para competir."})
    assert assistant.product_reason("HP OMEN", "Texto") == "QHD fluido para competir"


# ── modelo exacto de Amazon ──────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("name", "model", "title", "expected"),
    [
        ("HP OMEN 27q", "OMEN 27q G3", HP_TITLE, "HP OMEN 27q G3"),
        ("HP HyperX OMEN 27q", "OMEN 27q G3", HP_TITLE, "HP HyperX OMEN 27q G3"),
        ("HP HyperX OMEN 27q G3", "OMEN 27q G3", HP_TITLE, "HP HyperX OMEN 27q G3"),
        # Referencia de catálogo: no dice nada al lector y no está en el título.
        ("ASUS ROG Strix XG27AQDMES", "90LM0C80-B01171", ASUS_TITLE, "ASUS ROG Strix XG27AQDMES"),
        # El nombre cortado había perdido el código, que sí está en el título.
        ("Logitech G PRO X", "PRO X SUPERLIGHT 2", SUPERLIGHT_TITLE, "Logitech G PRO X SUPERLIGHT 2"),
        ("Sonos Beam", "Beam Gen 2", "Sonos Beam (Gen 2) Barra de sonido", "Sonos Beam Gen 2"),
        ("Sonos Beam", "Beam Gen 2", "Sonos Beam Barra de sonido", "Sonos Beam Gen 2"),
        ("Sonos Beam 2", "Beam Gen 2", "Sonos Beam (Gen 2)", "Sonos Beam 2"),
        ("Echo Dot", "Echo Dot (5.ª generación)", "Echo Dot (5.ª generación) Altavoz", "Echo Dot 5.ª generación"),
        # Una medida no es un número de modelo, con o sin espacio.
        ("Toshiba Canvio Basics", "Canvio Basics 1 TB", "Toshiba Canvio Basics 1 TB Disco", "Toshiba Canvio Basics"),
        ("Toshiba Canvio Basics", "Canvio Basics 1", "Toshiba Canvio Basics 1 TB Disco", "Toshiba Canvio Basics"),
        ("Anker Nano", "Nano 45 W", "Anker Nano 45 W Cargador", "Anker Nano"),
        ("Kindle Paperwhite", "Kindle Paperwhite 16 GB", "Kindle Paperwhite 16 GB", "Kindle Paperwhite"),
        ("LG UltraGear", 'UltraGear 27"', 'LG UltraGear 27" QHD', "LG UltraGear"),
        *[
            ("Marca Serie", f"Serie {amount} {unit}", f"Marca Serie {amount} {unit} Negro", "Marca Serie")
            for amount in ("5", "20")
            for unit in ("TB", "GB", "W", "Wh", "kWh", "mAh", "Ah", "A", "V", "Hz", "pulgadas", "inch", "litros", "L", "ml",
                         "kg", "g", "cm", "mm", "m", "h", "MP", "Pack", "uds", "piezas")
        ],
        # Pegada a la cifra, la «a» o la «m» es parte del modelo.
        ("Google Pixel", "Pixel 8a", "Google Pixel 8a 128 GB", "Google Pixel 8a"),
        ("Nothing Phone", "Phone (2a)", "Nothing Phone (2a) 128 GB", "Nothing Phone 2a"),
        ("Xiaomi Redmi", "Redmi 9A", "Xiaomi Redmi 9A 32 GB", "Xiaomi Redmi 9A"),
        ("Flashforge Adventurer", "Adventurer 5M", "Flashforge Adventurer 5M Impresora 3D", "Flashforge Adventurer 5M"),
        # Las cifras de la marca no son un código.
        ("Insta360 Ace Pro", "Ace Pro 2", "Insta360 Ace Pro 2 Cámara de acción", "Insta360 Ace Pro 2"),
        ("8BitDo Pro", "Pro 2", "8BitDo Pro 2 Mando Bluetooth", "8BitDo Pro 2"),
        ("Insta360 X5", "X5 CINSABNA", "Insta360 X5 CINSABNA Cámara", "Insta360 X5"),
        # Ya está, aunque vaya pegado o con guion.
        ("HP OMEN 27qG3", "OMEN 27q G3", HP_TITLE, "HP OMEN 27qG3"),
        ("HP OMEN 27q-G3", "OMEN 27q G3", HP_TITLE, "HP OMEN 27q-G3"),
        ("Crucial X9Pro", "X9 Pro", "Crucial X9 Pro 1TB SSD", "Crucial X9Pro"),
        ("Sony WH1000XM5", "WH-1000XM5", "Sony WH-1000XM5 Auriculares", "Sony WH1000XM5"),
        # Revisión del aparato y región; «v2» en el título sí es el nombre comercial.
        ("TP-Link Tapo C200", "Tapo C200(EU) V1", "TP-Link Tapo C200 Cámara", "TP-Link Tapo C200"),
        ("TP-Link Tapo", "Tapo C200(EU) V1", "TP-Link Tapo C200 Cámara", "TP-Link Tapo C200"),
        ("Jackery Explorer 1000", "Explorer 1000 v2", "Jackery Explorer 1000 v2 Estación", "Jackery Explorer 1000 v2"),
        ("ASUS ROG Strix OLED", "ROG Strix XG27AQDMES", ASUS_TITLE, "ASUS ROG Strix XG27AQDMES OLED"),
        ("Crucial X9", "X9 Pro", "Crucial X9 Pro 1TB SSD portátil", "Crucial X9 Pro"),
        # Lo que añade el modelo no distingue nada: el color no es otro producto.
        ("Sony WH-CH720N", "WH-CH720N Negro", "Sony WH-CH720N Auriculares", "Sony WH-CH720N"),
        ("Leitz IQ P4", "IQ P-4", "Leitz IQ P-4 Destructora", "Leitz IQ P4"),
        ("Marca Uno", "", "Marca Uno", "Marca Uno"),
        ("Unistellar Odyssey", "Odyssey Pro", "Unistellar Odyssey Pro N 85/320 Telescope", "Unistellar Odyssey Pro"),
        # Referencias internas y compatibilidades reales de amazon.es.
        (
            "Philips Sonicare DiamondClean 9900 Prestige", "HX9992/12",
            "Philips Sonicare DiamondClean Prestige 9900 (modelo HX9992/12)", "Philips Sonicare DiamondClean 9900 Prestige",
        ),
        ("Polaroid Go Gen 2", "6281", "Polaroid Bundle Go Gen 2 White + Black Clip (6281)", "Polaroid Go Gen 2"),
        ("Samsung 990 Pro", "MZ-V9P4T0BW", "Samsung 990 PRO 4TB SSD interno (MZ-V9P4T0BW)", "Samsung 990 Pro"),
        ("Airthings View Plus", "2960", "Airthings 2960 View Plus: monitor de radón", "Airthings View Plus"),
        ("Amazon Echo Show", "Echo Show 8", "Amazon Echo Show 8 | Pantalla HD", "Amazon Echo Show 8"),
        ("SEQURE S99", "S99-BC2", "SEQURE Soldador portátil S99, máximo 150 W", "SEQURE S99"),
        (
            "Seek Thermal Nano 300", "Nano 300 - iPhone 15 & 16",
            "Seek Thermal - Cámara Térmica Nano 300 para Apple iOS", "Seek Thermal Nano 300",
        ),
    ],
)
def test_el_nombre_lleva_lo_que_distingue_al_modelo_de_amazon(name, model, title, expected):
    assert complete_model(name, model, title) == expected


def test_un_nombre_con_un_codigo_que_no_es_del_producto_no_vale():
    assert names_only_known_codes("HP OMEN 27q G3", "OMEN 27q G3", HP_TITLE)
    assert not names_only_known_codes("HP OMEN 27q G2", "OMEN 27q G3", HP_TITLE)
    assert names_only_known_codes("Leitz IQ P4", "", "Leitz IQ P-4 Destructora")


@pytest.mark.parametrize(
    ("name", "title"),
    [
        ("Sony WH-1000XM5", "Sony WH1000XM5 Auriculares"),
        ("Sony WH1000XM5", "Sony WH-1000XM5 Auriculares"),
        ("Sonos Beam Gen 2", "Sonos Beam Gen2 Barra"),
        ("Sonos Beam Gen2", "Sonos Beam (Gen 2) Barra"),
        ("Echo Dot Gen 5", "Echo Dot (5.ª generación)"),
        ("SanDisk Extreme 1 TB", "SanDisk Extreme 1TB SSD"),
        ("HP OMEN 27qG3", "HP OMEN 27q G3"),
    ],
)
def test_un_codigo_escrito_con_otro_guion_o_espacio_es_el_mismo(name, title):
    assert names_only_known_codes(name, "", title)


@pytest.mark.parametrize(
    ("name", "title"),
    [
        ("Sony WH-1000XM5", "Sony WH-1000XM4 Auriculares"),
        ("Tapo C200", "TP-Link Tapo C2000 Cámara"),
        ("Tapo C200", "TP-Link Tapo C200X Cámara"),
        ("Sonos Beam Gen 2", "Sonos Beam Gen 1"),
    ],
)
def test_un_codigo_parecido_no_es_el_mismo(name, title):
    assert not names_only_known_codes(name, "", title)


def test_el_nombre_largo_no_pierde_lo_que_esta_en_el_modelo():
    assert short_name("Logitech G PRO X SUPERLIGHT 2", "PRO X SUPERLIGHT 2") == "Logitech G PRO X SUPERLIGHT 2"
    assert short_name(SUPERLIGHT_TITLE, "PRO X SUPERLIGHT 2") == "Logitech G PRO X SUPERLIGHT 2"
    assert short_name("RENPHO Balanza Peso Corporal con Pantalla Grande", "ES-CS20M") == "RENPHO Balanza Peso Corporal"
    assert short_name("RENPHO Balanza Peso Corporal con Pantalla de Datos", "Balanza de Peso") == "RENPHO Balanza Peso Corporal"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("El HP OMEN 27q G3 es bueno. El HP OMEN 27q brilla.", "El HP OMEN 27q G3 es bueno. El HP OMEN 27q G3 brilla."),
        ("Los HP OMEN 27qs y el HP OMEN 27q-X.", "Los HP OMEN 27qs y el HP OMEN 27q-X."),
        ("El OMEN 27q es QHD; el OMEN 27q G3, también.", "El OMEN 27q G3 es QHD; el OMEN 27q G3, también."),
        ("El **HP OMEN 27q** y el HP OMEN 27q (G3).", "El **HP OMEN 27q G3** y el HP OMEN 27q (G3)."),
        ("El HP OMEN 27qG3.", "El HP OMEN 27qG3."),
        ("La gama OMEN gusta.", "La gama OMEN gusta."),
    ],
)
def test_todas_las_menciones_llevan_el_nombre_completo(text, expected):
    assert use_full_name(text, "HP OMEN 27q", "HP OMEN 27q G3", ["MSI MAG 272F X24"]) == expected


def test_no_se_toca_otra_generacion_ni_otro_producto_del_articulo():
    text = "El HP OMEN 27q G2 y el HP OMEN 27q Curvo no son el HP OMEN 27q."
    expected = "El HP OMEN 27q G2 y el HP OMEN 27q Curvo no son el HP OMEN 27q G3."
    assert use_full_name(text, "HP OMEN 27q", "HP OMEN 27q G3", ["HP OMEN 27q Curvo"]) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("La Sonos Beam 2 suena bien.", "La Sonos Beam 2 suena bien."),
        ("La Sonos Beam (2.ª generación) suena.", "La Sonos Beam (2.ª generación) suena."),
        ("La Sonos Beam de 2ª generación suena.", "La Sonos Beam de 2ª generación suena."),
        ("La Sonos Beam (65 cm), la Sonos Beam (1 m) y la Sonos Beam 2,8 kg.", "La Sonos Beam Gen 2 (65 cm), la Sonos Beam Gen 2 (1 m) y la Sonos Beam Gen 2 2,8 kg."),
        ("La Sonos Beam suena.", "La Sonos Beam Gen 2 suena."),
    ],
)
def test_la_generacion_no_se_repite_si_ya_va_detras(text, expected):
    assert use_full_name(text, "Sonos Beam", "Sonos Beam Gen 2", []) == expected


def test_el_titulo_entero_se_recorta_aunque_el_modelo_acabe_en_un_color():
    title = "Logitech G PRO X SUPERLIGHT 2 Ratón Gaming Inalámbrico Ligero Color Negro"
    assert short_name(title, "PRO X SUPERLIGHT 2 Negro") == "Logitech G PRO X SUPERLIGHT 2"
    assert len(short_name(title, title).split()) == 8


def test_la_mencion_sin_marca_no_se_toca_si_puede_ser_de_otro_producto():
    text = "El OMEN 27q es QHD."
    assert use_full_name(text, "HP OMEN 27q", "HP OMEN 27q G3", ["HyperX OMEN 27q"]) == text
    # Sin código («el Beam») es una palabra corriente.
    assert use_full_name("El Beam suena bien.", "Sonos Beam", "Sonos Beam Gen 2", []) == "El Beam suena bien."


def test_la_ficha_lleva_el_modelo_de_amazon():
    assert "itemInfo.manufactureInfo" in RESOURCES
    client = AmazonProductClient.__new__(AmazonProductClient)
    client.settings = SimpleNamespace(amazon_affiliate_tag="test-21")
    item = {
        "asin": "B0HG71NLDB",
        "itemInfo": {
            "title": {"displayValue": HP_TITLE},
            "manufactureInfo": {"model": {"displayValue": "OMEN 27q G3"}},
        },
    }
    assert client._map_item(item, "B0HG71NLDB").model == "OMEN 27q G3"

    catalog = AmazonCatalog.__new__(AmazonCatalog)
    catalog._previews = lambda asins: {"B0HG71NLDB": ProductPreview(title=HP_TITLE, model="OMEN 27q G3")}
    assert catalog.facts(["B0HG71NLDB"])[0].model == "OMEN 27q G3"


def test_la_redactora_y_la_comprobacion_reciben_el_modelo(monkeypatch):
    assistant = OpenAIEditorialAssistant("test")
    prompts = []
    monkeypatch.setattr(assistant, "_ask", lambda content, **k: prompts.append(content))
    facts = ProductFacts("B0HG71NLDB", HP_TITLE, "HP", ("QHD",), None, True, model="OMEN 27q G3")
    assistant.write_section("Mejores monitores", "### X", facts)
    assistant.check_claims(facts, ["El OMEN 27q G3 es QHD."])
    assert len(prompts) >= 2
    assert all("OMEN 27q G3" in p.split("Frases escritas")[0] for p in prompts)
