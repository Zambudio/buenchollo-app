"""Conversión del artículo al documento Tiptap del blog (plantilla del artículo de VR)."""

from app.modules.blog.domain.content import validate_document
from app.modules.blog_autopublish.domain.article import parse_article
from app.modules.blog_autopublish.domain.editor_doc import ProductAssets, build_document
from app.tests.test_blog_autopublish_article import CHATGPT, CLAUDE

ALLOWED = frozenset({"amazon.es"})
LX85 = ProductAssets(
    image_url="https://cdn.example/lx85.png",
    affiliate_url="https://www.amazon.es/dp/B08V953DYC?tag=buenchollo0b-21",
    reason="la opción para volúmenes de oficina",
)
REXEL = ProductAssets(
    image_url="https://cdn.example/rexel.png",
    affiliate_url="https://www.amazon.es/dp/B07HZ92HVM?tag=buenchollo0b-21",
    reason="la mejor relación calidad-precio",
)


def _text(node):
    return "".join(c.get("text", "") for c in node.get("content", []))


def _items(node):
    assert node["type"] == "bulletList"
    return [_text(item["content"][0]) for item in node["content"]]


def _cells(row):
    return [_text(cell["content"][0]) for cell in row["content"]]


def _doc():
    return build_document(parse_article(CHATGPT), {"Fellowes LX85": LX85, "Rexel Momentum X410": REXEL})


def test_el_documento_pasa_la_validacion_del_blog():
    validate_document(_doc(), allowed_affiliate_domains=ALLOWED)


def test_niveles_de_encabezado_como_la_plantilla():
    headings = [(n["attrs"]["level"], _text(n)) for n in _doc()["content"] if n["type"] == "heading"]
    assert headings == [
        (3, "Resumen rápido: nuestra selección"),
        (3, "Cómo elegir"),
        (4, "Fellowes LX85: la opción para volúmenes de oficina"),
        (4, "Rexel Momentum X410: la mejor relación calidad-precio"),
        (3, "Conclusión: veredicto BuenChollo Tech"),
    ]


def test_producto_imagen_centrada_listas_y_ficha_manual():
    nodes = _doc()["content"]
    start = next(i for i, n in enumerate(nodes) if n["type"] == "heading" and "LX85" in _text(n))
    section = nodes[start + 1:]
    image = section[0]
    assert image["type"] == "image"
    assert image["attrs"]["src"] == LX85.image_url
    assert image["attrs"]["align"] == "center"
    assert image["attrs"]["width"] == "normal"
    texts = [_text(n) for n in section]
    pros = texts.index("Ventajas:")
    cons = texts.index("A tener en cuenta:")
    assert _items(section[pros + 1]) == ["Ciclo de 20 minutos.", "Ruedas."]
    assert _items(section[cons + 1]) == ["Es voluminosa."]
    card = section[cons + 2]
    assert card["type"] == "productRecommendation"
    assert card["attrs"]["mode"] == "manual"
    assert card["attrs"]["affiliate_url"] == LX85.affiliate_url
    assert card["attrs"]["image_url"] == LX85.image_url
    assert card["attrs"]["button_text"] == "Ver en Amazon"


def test_motivo_del_markdown_manda_sobre_el_de_la_ia():
    article = parse_article(CLAUDE)
    assets = {"Meta Quest 3": ProductAssets(reason="otro motivo")}
    doc = build_document(article, assets)
    h4 = [_text(n) for n in doc["content"] if n["type"] == "heading" and n["attrs"]["level"] == 4]
    assert h4[0] == "Meta Quest 3: la opción más completa"


def test_sin_enlace_no_hay_ficha_ni_imagen_sin_foto():
    doc = build_document(parse_article(CLAUDE), {})
    types = {n["type"] for n in doc["content"]}
    assert "productRecommendation" not in types
    assert "image" not in types


def test_resumen_rapido_tras_la_intro_con_cada_producto_y_su_motivo():
    nodes = _doc()["content"]
    start = next(i for i, n in enumerate(nodes) if n["type"] == "heading")
    assert _text(nodes[start]) == "Resumen rápido: nuestra selección"
    assert all(n["type"] == "paragraph" for n in nodes[:start])
    summary = nodes[start + 1]
    assert summary["type"] == "table"
    assert [_cells(row) for row in summary["content"]] == [
        ["Modelo", "Por qué elegirlo"],
        ["Fellowes LX85", "La opción para volúmenes de oficina"],
        ["Rexel Momentum X410", "La mejor relación calidad-precio"],
    ]
    assert summary["content"][0]["content"][0]["type"] == "tableHeader"


def test_sin_dos_productos_con_ficha_no_hay_resumen():
    doc = build_document(parse_article(CHATGPT), {"Fellowes LX85": LX85})
    assert not any(_text(n).startswith("Resumen rápido") for n in doc["content"] if n["type"] == "heading")


def test_la_conclusion_va_en_el_recuadro_veredicto():
    nodes = _doc()["content"]
    assert nodes[-2]["type"] == "heading" and _text(nodes[-2]) == "Conclusión: veredicto BuenChollo Tech"
    box = nodes[-1]
    assert box["type"] == "callout" and box["attrs"]["variant"] == "verdict"
    assert [_text(n) for n in box["content"]] == ["Elige según tu volumen."]


LISTS_AND_TABLE = """# Mejores SAI

Intro.

## Cómo elegir

También conviene revisar:

- **Topología:** line-interactive.
- **Onda:** sinusoidal pura.

| Modelo | Potencia |
|---|---|
| APC | 960 W |
| Eaton | 900 W |

Texto final.
"""


def test_listas_y_tablas_del_markdown():
    doc = build_document(parse_article(LISTS_AND_TABLE), {})
    validate_document(doc, allowed_affiliate_domains=ALLOWED)
    types = [n["type"] for n in doc["content"]]
    assert types == ["paragraph", "heading", "paragraph", "bulletList", "table", "paragraph"]
    assert _items(doc["content"][3]) == ["Topología: line-interactive.", "Onda: sinusoidal pura."]
    assert [_cells(r) for r in doc["content"][4]["content"]] == [["Modelo", "Potencia"], ["APC", "960 W"], ["Eaton", "900 W"]]


CONCLUSION_WITH_LIST = """# Mejores SAI

Intro.

## Conclusión

Elige según tu uso.

- Para el NAS, el pequeño.
- Para gaming, el grande.

Cierre.
"""


def test_el_recuadro_veredicto_solo_lleva_parrafos():
    """El `callout` del editor es `paragraph+`: la lista queda fuera del recuadro."""
    doc = build_document(parse_article(CONCLUSION_WITH_LIST), {})
    validate_document(doc, allowed_affiliate_domains=ALLOWED)
    types = [n["type"] for n in doc["content"]]
    assert types == ["paragraph", "heading", "callout", "bulletList", "paragraph"]
    box = doc["content"][2]
    assert all(n["type"] == "paragraph" for n in box["content"])
    assert [_text(n) for n in box["content"]] == ["Elige según tu uso."]


IRREGULAR_TABLE = """# Mejores SAI

## Comparativa

| Modelo | Potencia |
|---|---|
| APC | 960 W | Onda pura | Con USB |
| Eaton |

| Solo cabecera |
"""


def test_tabla_irregular_sin_perder_celdas():
    doc = build_document(parse_article(IRREGULAR_TABLE), {})
    validate_document(doc, allowed_affiliate_domains=ALLOWED)
    tables = [n for n in doc["content"] if n["type"] == "table"]
    assert [_cells(r) for r in tables[0]["content"]] == [
        ["Modelo", "Potencia", "", ""],
        ["APC", "960 W", "Onda pura", "Con USB"],
        ["Eaton", "", "", ""],
    ]
    assert [_cells(r) for r in tables[1]["content"]] == [["Solo cabecera"]]


NESTED_LIST = """# Mejores SAI

## Cómo elegir

- Potencia:
  - Para el router, 300 W.
    - Con NAS, algo más.
  - Para el PC, 900 W.
- Onda:
\t- Sinusoidal pura.
- Autonomía.
"""


def _tree(node):
    """[(texto, [subítems…])] de un `bulletList`."""
    out = []
    for item in node["content"]:
        assert item["type"] == "listItem"
        sub = [_tree(child) for child in item["content"][1:] if child["type"] == "bulletList"]
        out.append((_text(item["content"][0]), sub[0] if sub else []))
    return out


def test_listas_anidadas_por_sangrado():
    doc = build_document(parse_article(NESTED_LIST), {})
    validate_document(doc, allowed_affiliate_domains=ALLOWED)
    lists = [n for n in doc["content"] if n["type"] == "bulletList"]
    assert len(lists) == 1
    assert _tree(lists[0]) == [
        ("Potencia:", [
            ("Para el router, 300 W.", [("Con NAS, algo más.", [])]),
            ("Para el PC, 900 W.", []),
        ]),
        ("Onda:", [("Sinusoidal pura.", [])]),
        ("Autonomía.", []),
    ]


def test_un_salto_de_sangrado_sin_padre_no_pierde_texto():
    doc = build_document(parse_article("# T\n\n## S\n\n    - Hondo.\n- Raíz.\n        - Muy hondo.\n"), {})
    validate_document(doc, allowed_affiliate_domains=ALLOWED)
    lists = [n for n in doc["content"] if n["type"] == "bulletList"]
    assert _tree(lists[0]) == [("Hondo.", []), ("Raíz.", [("Muy hondo.", [])])]
