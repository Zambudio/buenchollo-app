"""Emparejado de productos con Amazon, categorías y poda de productos retirados."""

import pytest

from app.modules.blog_autopublish.domain.article import BulletList, Paragraph, Table, parse_article, plain
from app.modules.blog_autopublish.domain.matching import (
    article_topic,
    best_candidates,
    exact_name_match,
    is_bundle_or_accessory,
    match_category,
    title_names_model,
)
from app.modules.blog_autopublish.domain.pruning import (
    Slot,
    apply_rewrites,
    fragments_to_rewrite,
    mention_terms,
    mentions,
    prune,
    short_name,
)


def test_el_titulo_debe_nombrar_marca_y_codigo():
    assert title_names_model("Leitz IQ Home Office P4", "Leitz IQ Home Office P-4 Destructora")
    assert title_names_model("Fellowes LX85", "Fellowes LX85 - Trituradora de papel")
    assert not title_names_model("Fellowes LX85", "Fellowes LX65 - Trituradora")
    assert not title_names_model("Fellowes LX85", "Rexel LX85 compatible")
    # Sin código de modelo, todas las palabras del nombre.
    assert title_names_model("Echo Show", "Amazon Echo Show 8")
    assert not title_names_model("Echo Show", "Amazon Echo Dot")


def test_packs_y_recambios_no_cuentan():
    assert is_bundle_or_accessory("Fellowes LX85 + pack de 10 hojas lubricantes")
    assert is_bundle_or_accessory("Recambio de bolsas para destructora")
    assert not is_bundle_or_accessory("Fellowes LX85 - Trituradora de papel")


def test_con_varias_palabras_de_serie_gana_la_mayor_cobertura():
    titles = [
        "Leitz IQ Slim Home Office P4 destructora",
        "Leitz IQ Home Office P4 destructora",
        "Leitz IQ Home Office P4 + lote de bolsas",
    ]
    assert best_candidates("Leitz IQ Home Office P4", titles) == [0, 1]
    assert exact_name_match("Leitz IQ Home Office P4", titles) == 1


def test_coincidencia_exacta_al_inicio_sin_variante():
    titles = ["Fellowes LX85 Slim", "Fellowes LX85 - Trituradora P-4", "Otra cosa"]
    assert exact_name_match("Fellowes Powershred LX85", titles) == 1
    assert exact_name_match("Fellowes Powershred LX85", ["Fellowes LX85 Slim"]) is None


def test_tema_del_articulo_y_categoria():
    assert article_topic("Mejores destructoras de papel de 2026") == "destructoras de papel"
    assert article_topic("Las mejores gafas VR en 2026: guía") == "gafas VR"
    assert match_category("Informática", ["Audio", "informatica"]) == 1
    assert match_category("Hogar inteligente y oficina", ["Audio"]) is None
    assert match_category(None, ["Audio"]) is None


ARTICLE = """# Mejores destructoras

Hemos comparado cuatro modelos P-4.

Si quieres algo barato, la Hama Premium M10 cumple.

### Fellowes LX85

Más capacidad que la Hama Premium M10.

Ventajas:

- Ciclo largo.

### Rexel Momentum X410

Equilibrada.

Ventajas:

- Papelera grande.

### Leitz IQ P4

Silenciosa.

Ventajas:

- Silencio.

### Hama Premium M10

Barata.

Ventajas:

- Precio.
"""


def test_poda_y_menciones_a_reescribir():
    article = parse_article(ARTICLE)
    pruned = prune(article, ["Hama Premium M10"])
    assert [p.name for p in pruned.products] == ["Fellowes LX85", "Rexel Momentum X410", "Leitz IQ P4"]
    fragments = fragments_to_rewrite(pruned, ["Hama Premium M10"], old_count=4)
    texts = [text for _, text in fragments]
    assert texts == [
        "Hemos comparado cuatro modelos P-4.",
        "Si quieres algo barato, la Hama Premium M10 cumple.",
        "Más capacidad que la Hama Premium M10.",
    ]
    assert fragments[2][0] == Slot("body", 2, 0)


def test_aplicar_reescrituras_y_vacio_elimina():
    pruned = prune(parse_article(ARTICLE), ["Hama Premium M10"])
    fragments = fragments_to_rewrite(pruned, ["Hama Premium M10"], old_count=4)
    result = apply_rewrites(pruned, [
        (fragments[0][0], "Hemos comparado tres modelos P-4."),
        (fragments[1][0], ""),
        (fragments[2][0], "Más capacidad que el resto."),
    ])
    paragraphs = [plain(b.runs) for b in result.blocks if isinstance(b, Paragraph)]
    assert paragraphs == ["Hemos comparado tres modelos P-4."]
    assert plain(result.products[0].body[0].runs) == "Más capacidad que el resto."


def test_variante_tras_el_modelo_completo_no_cuenta():
    titles = ["Xiaomi Smart Band 9 Active, Schermo TFT", "Xiaomi Smart Band 9, pantalla AMOLED"]
    assert exact_name_match("Xiaomi Smart Band 9", titles) == 1
    assert exact_name_match("Xiaomi Smart Band 9", titles[:1]) is None


def test_los_tags_siguen_al_producto():
    from app.modules.blog_autopublish.domain.pruning import swap_tag

    assert swap_tag(["ANC", "Sony WF-C700N"], "Sony WF-C700N", "Sony WH-CH720N") == ["ANC", "Sony WH-CH720N"]
    assert swap_tag(["ANC", "sony wf-c700n"], "Sony WF-C700N", None) == ["ANC"]


def test_variante_del_nombre_es_obligatoria_en_el_titulo():
    assert not title_names_model("Crucial X9 Pro", "Crucial X9 SSD 1TB Portátil")
    assert title_names_model("Crucial X9 Pro", "Crucial X9 Pro SSD 1TB Portátil")
    assert title_names_model("Amazfit Active MAX", "Amazfit Active MAX Reloj 48mm")


def test_sin_codigo_un_numero_tras_el_nombre_es_otro_modelo():
    titles = ["Logitech MX Brio 705 for Business, Cámara Web 4K", "Logitech MX Brio, webcam 4K"]
    assert exact_name_match("Logitech MX Brio", titles) == 1


def test_nombre_de_sustituto_corto():
    assert short_name("Sony WH-CH720N") == "Sony WH-CH720N"
    assert short_name("SANDISK Portable SSD 1 TB") == "SANDISK Portable SSD 1 TB"
    assert (
        short_name("RENPHO Balanza Peso Corporal con Pantalla Grande 7 Datos Corporales")
        == "RENPHO Balanza Peso Corporal"
    )


def test_mencion_por_codigo_del_producto_cambiado():
    terms = mention_terms(
        ["Anker Power Bank 20000mAh 87W"],
        ["Anker Zolo Power Bank", "Xiaomi HyperCharge 25000mAh 212W"],
    )
    assert mentions("la **Anker 20000mAh 87W** es la apuesta más razonable", terms, None)
    assert not mentions("la **Anker Zolo** es la apuesta más razonable", terms, None)


WITH_LIST_AND_TABLE = """# Mejores SAI

Intro.

## Cómo elegir

- El **APC BR1600SI** es el más completo.
- Mira siempre los vatios reales.

| Modelo | Potencia |
|---|---|
| APC BR1600SI | 960 W |
| Eaton 5E | 900 W |

| Uso | Potencia mínima |
|---|---|
| Router y NAS | 300 W |
| PC gaming | 900 W |

### APC BR1600SI: el más completo

Texto.

**Ventajas:**

- Onda pura.

### Eaton 5E: el más barato

Texto.

**Ventajas:**

- Barato.

### CyberPower CP1500: para gaming

Texto.

**Ventajas:**

- Pantalla.
"""


def test_quitar_un_producto_quita_las_tablas_que_lo_nombran_y_marca_sus_items_de_lista():
    article = prune(parse_article(WITH_LIST_AND_TABLE), ["APC BR1600SI"])
    tables = [b for b in article.blocks if isinstance(b, Table)]
    assert len(tables) == 1 and plain(tables[0].rows[0][0]) == "Uso"
    slots = fragments_to_rewrite(article, ["APC BR1600SI"], 3)
    assert [(s.kind, s.item) for s, _ in slots] == [("list", 0)]


def test_un_item_de_lista_reescrito_o_vaciado():
    article = prune(parse_article(WITH_LIST_AND_TABLE), ["APC BR1600SI"])
    slot, _ = fragments_to_rewrite(article, ["APC BR1600SI"], 3)[0]
    rewritten = apply_rewrites(article, [(slot, "El **Eaton 5E** es el más barato.")])
    lists = [b for b in rewritten.blocks if isinstance(b, BulletList)]
    assert [plain(i) for i in lists[0].items] == ["El Eaton 5E es el más barato.", "Mira siempre los vatios reales."]
    emptied = apply_rewrites(article, [(slot, "")])
    lists = [b for b in emptied.blocks if isinstance(b, BulletList)]
    assert [plain(i) for i in lists[0].items] == ["Mira siempre los vatios reales."]


def test_vaciar_un_item_padre_conserva_sus_subitems_y_el_anidado():
    md = """# T

## S

- El **APC BR1600SI** como base:
  - Onda pura.
- Mira los vatios.

### APC BR1600SI: el más completo

Texto.

### Eaton 5E: el más barato

Texto.

### CyberPower CP1500: para gaming

Texto.
"""
    article = prune(parse_article(md), ["APC BR1600SI"])
    slots = fragments_to_rewrite(article, ["APC BR1600SI"], 3)
    assert [(s.kind, s.item) for s, _ in slots] == [("list", 0)]
    emptied = apply_rewrites(article, [(slots[0][0], "")])
    lst = next(b for b in emptied.blocks if isinstance(b, BulletList))
    assert [plain(i) for i in lst.items] == ["Onda pura.", "Mira los vatios."]
    assert lst.depths == (1, 0)
    rewritten = apply_rewrites(article, [(slots[0][0], "El **Eaton 5E** como base:")])
    lst = next(b for b in rewritten.blocks if isinstance(b, BulletList))
    assert lst.depths == (0, 1, 0)


# ── accesorios de otra marca que nombran el modelo ───────────────────────────

WORX = "WORX Landroid M700 Plus (WR167E)"
WORX_ROBOT = "WORX Robot cortacésped Landroid M700 Plus 20V Máx. | WR167E | Superficie de hasta 700m2"


def test_un_accesorio_compatible_con_el_modelo_no_es_el_modelo():
    """Caso real (2026-12-22): la fuente de alimentación repite el nombre exacto y
    ganaba al robot en un artículo de robots cortacésped."""
    titles = [
        "vhbw Fuente de alimentación Compatible con WORX Landroid M700 Plus WR167E | Robot cortacésped - 21,7 V",
        "Ruedas para robot cortacésped Worx Landroid M700 Plus, compatibles con WR141E / WR165E / WR167E",
        "Cuchillas para WORX Landroid M700 Plus WR167E",
        WORX_ROBOT,
    ]
    assert best_candidates(WORX, titles) == [3]
    assert best_candidates(WORX, titles[:3]) == []
    # También un accesorio de la propia marca o un estuche (publicado el 2026-12-20).
    for name, title in (
        ("eufy Video Doorbell E340", "eufy Security Timbre Adicional con Chime Interior | Compatible con Video Doorbell E340"),
        ("Razer Pro Click V2 Vertical", "Geekria Estuche rígido para Razer Pro Click V2 Vertical"),
    ):
        assert best_candidates(name, [title]) == [], title


def test_un_producto_que_dice_con_que_es_compatible_sigue_valiendo():
    for name, title in (
        ("Tapo P110M", "Tapo P110M Enchufe inteligente Matter, compatible con Alexa y Google Home"),
        ("Motorola Moto Tag 2", "Motorola Moto Tag 2, localizador compatible con Android"),
        ("Shokz OpenMove", "Auriculares para correr SHOKZ OpenMove"),
        ("X-Sense XS01-WX", "X-Sense Detector de Humo, Compatible con la Aplicación de X-Sense Home Security, XS01-WX"),
    ):
        assert best_candidates(name, [title]) == [0], title


RAZER = "Razer Pro Click V2"
# Título real de amazon.es (B0G5YGJG9L, 2026-12-22).
RAZER_CASE = (
    "OURHZTB Funda ergonómica para mouse inalámbrico Razer Pro Click V2, funda rígida de transporte de viaje, "
    "funda protectora a prueba de golpes, bolsa de almacenamiento"
)


@pytest.mark.parametrize("case", [RAZER_CASE, "Geekria Estuche rígido para ratón Razer Pro Click V2"])
def test_una_funda_para_el_modelo_nunca_es_la_coincidencia_exacta(case):
    """Con palabras entre «para» y la marca la funda llega a la IA, pero no gana
    por orden ni aunque sea la única."""
    mouse = "Razer Pro Click V2 - Ratón inalámbrico ergonómico"
    assert exact_name_match(RAZER, [case, mouse]) == 1
    assert exact_name_match(RAZER, [case]) is None


def test_lo_que_va_tras_el_modelo_no_quita_la_coincidencia_exacta():
    assert exact_name_match(RAZER, ["Ratón Razer Pro Click V2 para oficina, compatible con Windows"]) == 0


def test_la_raya_tambien_cierra_el_compatible_con():
    assert title_names_model("X-Sense XS01-WX", "X-Sense Detector Compatible con la App – XS01-WX")


@pytest.mark.parametrize(
    ("name", "accessory", "product"),
    [
        (RAZER, "Funda protectora Razer Pro Click V2", "Razer Pro Click V2 - Ratón Vertical"),
        (WORX, "Cuchillas de repuesto WORX Landroid M700 Plus WR167E", "Robot cortacésped WORX Landroid M700 Plus WR167E"),
        ("Fellowes LX85", "Fellowes LX85 bolsas de residuos", "Fellowes LX85 - Trituradora de Papel"),
    ],
)
def test_un_accesorio_sin_para_tampoco_es_la_coincidencia_exacta(name, accessory, product):
    assert exact_name_match(name, [accessory]) is None
    assert exact_name_match(name, [accessory, product]) == 1
    assert best_candidates(name, [product]) == [0]


def test_si_se_busca_el_accesorio_sigue_siendo_exacto():
    assert exact_name_match("Spigen Funda Tough Armor", ["Spigen Funda Tough Armor negra"]) == 0
