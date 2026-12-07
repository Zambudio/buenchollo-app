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


def _doc():
    return build_document(parse_article(CHATGPT), {"Fellowes LX85": LX85, "Rexel Momentum X410": REXEL})


def test_el_documento_pasa_la_validacion_del_blog():
    validate_document(_doc(), allowed_affiliate_domains=ALLOWED)


def test_niveles_de_encabezado_como_la_plantilla():
    headings = [(n["attrs"]["level"], _text(n)) for n in _doc()["content"] if n["type"] == "heading"]
    assert headings == [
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
    assert texts[pros + 1:cons] == ["Ciclo de 20 minutos.", "Ruedas."]
    assert texts[cons + 1] == "Es voluminosa."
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
