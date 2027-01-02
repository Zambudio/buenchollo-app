"""Un sustituto tiene que ser del mismo tipo de producto según Amazon, diga lo
que diga la IA. Títulos y categorías reales de amazon.es (2026-12-22)."""

import pytest

from app.modules.blog_autopublish.application.builder import ArticleBuilder
from app.modules.blog_autopublish.domain.ports import AmazonCandidate, ProductFacts
from app.modules.blog_autopublish.domain.product_type import infer_type
from app.modules.blog_autopublish.infrastructure.amazon_catalog import category_ids
from app.tests.test_blog_autopublish_builder import CATEGORIES, FOLDER, FakeAssistant, FakeCatalog, FakeCovers, FakeRemover, FakeSource, FakeStore

STATIONS, AIR_METERS = "5940750031", "6684293031"


def _candidate(asin, title, *categories):
    return AmazonCandidate(asin, title, f"https://m.media-amazon.com/{asin}.jpg", frozenset(categories))


SWITCHBOT = _candidate(
    "B0DBVDWB6G",
    "SwitchBot Monitor Calidad del Aire Interior, Estacion Meteorologica con Alarma CO2, Detectores de CO2, "
    "Termometro con APP, Bluetooth, Archivo de Datos 2-Años, se requiere SwitchBot Hub",
    AIR_METERS,
)
SAINLOGIC = _candidate("B0H8P6WLL8", "Sainlogic SA9 Estación meteorológica wifi 5 y 2,4 GHz, 8,5 pulgadas", STATIONS)
BRESSER = _candidate("B0D6NHKT4Y", "Bresser Estación meteorológica WiFi de 11 días 4Cast CV 7 en 1 solar", STATIONS)
ECOWITT = _candidate("B0991GVBYK", "Ecowitt Estación meteorológica inalámbrica Wi-Fi WS2910", STATIONS)
TOPIC_RESULTS = [SAINLOGIC, BRESSER, ECOWITT, SWITCHBOT]


def test_un_medidor_de_co2_no_es_una_estacion_meteorologica_aunque_su_titulo_lo_diga():
    kind = infer_type("estaciones meteorológicas WiFi", TOPIC_RESULTS)
    assert not kind.matches(SWITCHBOT)
    assert all(kind.matches(c) for c in (SAINLOGIC, BRESSER, ECOWITT))


def _meters(count):
    return [_candidate(f"M{i}", f"{SWITCHBOT.title} {i}", AIR_METERS) for i in range(count)]


def _stations(count):
    return [_candidate(f"S{i}", f"Estación meteorológica WiFi modelo {i}", STATIONS) for i in range(count)]


def _others(count):
    return [_candidate(f"O{i}", f"Soporte de pared {i}", f"otra-{i}") for i in range(count)]


@pytest.mark.parametrize(
    ("stations", "meters", "others"),
    [(4, 4, 2), (5, 5, 0), (4, 6, 0), (6, 4, 0), (5, 2, 3), (4, 0, 6)],
)
def test_sin_una_unica_categoria_dominante_no_hay_tipo(stations, meters, others):
    """Con 4 estaciones y 4 medidores de CO₂ no se sabe cuál es el tipo: antes
    valían las dos categorías y el SwitchBot volvía a entrar."""
    results = _stations(stations) + _meters(meters) + _others(others)
    assert infer_type("estaciones meteorológicas WiFi", results) is None


def test_una_categoria_dominante_descarta_a_la_minoritaria():
    kind = infer_type("estaciones meteorológicas WiFi", _stations(7) + _meters(3))
    assert kind.category == STATIONS
    assert kind.matches(SAINLOGIC) and not kind.matches(SWITCHBOT)


def test_una_segunda_categoria_de_los_mismos_productos_no_crea_ambiguedad():
    """«Auriculares gaming» también están en «Auriculares para juegos»."""
    results = [_candidate(f"A{i}", "Auriculares gaming", "gaming", *(["juegos"] if i < 5 else [])) for i in range(9)]
    assert infer_type("Auriculares Gaming", results).category == "gaming"


def test_dos_categorias_empatadas_en_los_mismos_productos_son_ambiguas():
    results = [_candidate(f"A{i}", "Auriculares gaming", "gaming", "audio") for i in range(9)]
    assert infer_type("Auriculares Gaming", results) is None


def test_misma_categoria_pero_otro_producto_tampoco_vale():
    """Amazon mete los limpiacristales en «Robots aspiradores»."""
    windows = [_candidate(f"W{i}", f"Robot limpiacristales marca {i}", "robots") for i in range(6)]
    kind = infer_type("robots limpiacristales", windows)
    assert not kind.matches(_candidate("V", "Robot aspirador y friegasuelos con LiDAR", "robots"))
    assert kind.matches(_candidate("H", "HOBOT-S7 Robot Limpiacristales", "robots"))


@pytest.mark.parametrize(
    "results",
    [
        [],
        TOPIC_RESULTS[:2],
        [_candidate(f"X{i}", "Estación meteorológica WiFi", f"cat-{i}") for i in range(8)],
        [_candidate(f"X{i}", "Estación meteorológica WiFi") for i in range(8)],
        [_candidate(f"X{i}", f"Artículo {i}", STATIONS) for i in range(8)],
    ],
    ids=["sin resultados", "pocos", "categorias dispersas", "sin categoria", "titulos que no nombran el tema"],
)
def test_sin_un_tipo_claro_no_hay_tipo(results):
    assert infer_type("estaciones meteorológicas WiFi", results) is None


def _kind(topic, *titles):
    return infer_type(topic, [_candidate(f"T{i}", title, "cat") for i, title in enumerate(titles * 3)])


def test_un_accesorio_para_el_tipo_no_es_del_tipo():
    """Mismas palabras y misma categoría, pero son otra cosa."""
    kind = _kind("destructoras de papel", "Fellowes 12Ms Destructora de papel", "Rexel destructora de papel para oficina")
    assert kind.matches(_candidate("D", "Leitz Destructora de papel, compatible con bolsas Rexel", "cat"))
    for title in (
        "vhbw Aceite Compatible con Destructora de papel Fellowes 12Ms",
        "Papel lubricante para destructora de papel",
        "vhbw Cuchilla compatible con Fellowes | Destructora de papel - 12Ms",
    ):
        assert not kind.matches(_candidate("A", title, "cat")), title


@pytest.mark.parametrize(("named", "head"), [(7, "destructora"), (6, None)])
def test_la_cabeza_del_tema_se_exige_desde_el_70_por_ciento(named, head):
    titles = ["Destructora de papel"] * named + ["Aceite para destructora de papel"] * (10 - named)
    results = [_candidate(f"T{i}", title, "cat") for i, title in enumerate(titles)]
    assert infer_type("destructoras de papel", results).head == head


def test_un_para_en_medio_del_titulo_no_descarta_el_producto():
    """Título real de amazon.es (2026-12-22)."""
    kind = _kind("barras de sonido para TV", "Sony HT-S400 Barra de sonido", "LG Barra de sonido para TV")
    assert kind.head == "barra"
    assert kind.matches(_candidate("B", "Bose Altavoz para TV (2.ª generación) - Barra de Sonido compacta", "cat"))


@pytest.mark.parametrize(
    ("topic", "titles", "good"),
    [
        ("fundas para iPad", ("Funda para iPad 11", "ESR Funda compatible con iPad Air"), "MoKo Funda Compatible con iPad 11"),
        ("soportes para monitor", ("Soporte para monitor", "HUANUO Soporte de mesa para monitor"), "Ergotron Soporte para Monitor LX"),
        ("cargadores USB-C", ("Anker Cargador USB-C", "UGREEN Cargador USB-C para iPhone"), "Baseus Cargador compatible con iPhone, USB-C"),
        # El tema no dice qué es cada producto: no se exige.
        ("accesorios para tablet", ("Funda para tablet", "Soporte para tablet"), "Lápiz para tablet"),
    ],
)
def test_si_el_tema_ya_es_un_accesorio_no_se_descartan(topic, titles, good):
    assert _kind(topic, *titles).matches(_candidate("G", good, "cat"))


def test_las_palabras_vacias_no_definen_un_tipo():
    results = [_candidate(f"G{i}", "Estabilizador para smartphone con trípode", "gimbals") for i in range(6)]
    assert infer_type("gimbals para móvil", results) is None


def test_solo_cuentan_las_categorias_reales_de_amazon():
    def node(node_id, *ancestors):
        parent = None
        for name in reversed(ancestors):
            parent = {"displayName": name, **({"ancestor": parent} if parent else {})}
        return {"id": node_id, "ancestor": parent}

    item = {"browseNodeInfo": {"browseNodes": [
        node(STATIONS, "Jardín", "Categorías", "Terraza y Jardín"),
        node("promo", "Arborist Merchandising Root", "Electrónica"),
        node("monitores", "Categorías", "Informática"),
        {"id": "sin-ancestro"},
    ]}}
    assert category_ids(item) == {STATIONS, "monitores"}
    assert category_ids({}) == frozenset()


# ── el caso completo: la IA elegiría el medidor de CO₂ con confianza alta ─────

MARKDOWN = """* **Slug:** estaciones
* **Extracto:** Comparamos estaciones.
* **Categoría:** Oficina
* **Tags:** WiFi
* **Título SEO:** Estaciones
* **Descripción SEO:** Comparativa de estaciones.
* **Alt de portada:** Estaciones

# Mejores estaciones meteorológicas WiFi de 2026

Comparamos tres estaciones.
""" + "".join(
    f"\n### {name}: motivo {i}\n\nMide el tiempo.\n\n**Ventajas:**\n\n- Completa.\n\n**A tener en cuenta:**\n\n- Ocupa.\n"
    for i, name in enumerate(("Netatmo Smart Weather Station", "Bresser 4Cast CV", "Ecowitt WS2910"))
)


class StationSource(FakeSource):
    def __init__(self):
        super().__init__()
        self.files["md"] = MARKDOWN.encode()

    def download(self, file_id):
        return MARKDOWN.encode() if file_id == "md" else super().download(file_id)


class StationCatalog(FakeCatalog):
    def __init__(self, substitutes, topic=TOPIC_RESULTS):
        self.substitutes, self.topic = substitutes, topic

    def search(self, keywords):
        if keywords == "estación CO2 interior":
            return self.substitutes
        if keywords == "estaciones meteorológicas WiFi":
            if isinstance(self.topic, Exception):
                raise self.topic
            return self.topic
        return next((r for k, r in {"Bresser": [BRESSER], "Ecowitt": [ECOWITT]}.items() if keywords.startswith(k)), [])

    def facts(self, asins):
        return [ProductFacts(a, f"Producto {a}", "Marca", ("Mide la temperatura",), "https://m.media-amazon.com/x.jpg", True,
                             model=a)
                for a in asins]


class EagerAssistant(FakeAssistant):
    """Acepta el primer candidato que le ofrezcan, siempre seguro de sí mismo."""

    def __init__(self):
        super().__init__()
        self.offered = []

    def substitute_query(self, article_title, section):
        return "estación CO2 interior"

    def choose_substitute(self, article_title, section, candidates):
        self.offered += [c.asin for c in candidates]
        return 0

    def write_section(self, article_title, section, product):
        return {"name": f"Marca {product.asin}", "reason": "para casa", "paragraphs": ["Mide la temperatura."],
                "pros": ["Mide la temperatura."], "cons": ["Solo mide la temperatura."]}


def _build(catalog):
    assistant = EagerAssistant()
    built = ArticleBuilder(StationSource(), catalog, FakeRemover(), FakeStore(), assistant, FakeCovers()).build(FOLDER, CATEGORIES)
    return built, assistant


def test_netatmo_nunca_se_sustituye_por_el_medidor_de_co2():
    built, assistant = _build(StationCatalog([SWITCHBOT]))
    assert assistant.offered == [], "a la IA ni se le ofrece"
    assert {p.asin for p in built.products} == {"B0D6NHKT4Y", "B0991GVBYK"}
    assert any("Netatmo Smart Weather Station" in n and "se quita" in n for n in built.notes)


def test_entre_varios_candidatos_solo_se_ofrecen_los_del_mismo_tipo():
    built, assistant = _build(StationCatalog([SWITCHBOT, SAINLOGIC]))
    assert assistant.offered == ["B0H8P6WLL8"]
    assert "B0H8P6WLL8" in {p.asin for p in built.products}


def test_un_accesorio_no_se_ofrece_como_sustituto():
    accessory = _candidate("ACC", "vhbw Batería compatible con estación meteorológica WiFi Netatmo", STATIONS)
    built, assistant = _build(StationCatalog([accessory, SAINLOGIC]))
    assert assistant.offered == ["B0H8P6WLL8"]
    assert "ACC" not in {p.asin for p in built.products}


@pytest.mark.parametrize("topic", [[], RuntimeError("Amazon no responde")], ids=["sin tipo", "Amazon falla"])
def test_si_no_se_sabe_el_tipo_no_hay_sustituto(topic):
    built, assistant = _build(StationCatalog([SAINLOGIC], topic))
    assert assistant.offered == []
    assert any("tipo de producto" in n for n in built.notes)
