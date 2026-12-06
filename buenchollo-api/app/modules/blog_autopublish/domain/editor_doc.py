"""Conversión de un `Article` al documento Tiptap del blog (lógica pura).

Replica la plantilla de los artículos publicados a mano («Mejores gafas de
realidad virtual de 2026 para jugar»):

- `##` del Markdown → H3 y `###` (producto) → H4, en negrita.
- Por producto: H4 «Nombre: motivo», imagen centrada de ancho normal, análisis,
  «Ventajas:» y cada ventaja en su párrafo, «A tener en cuenta:» y cada
  limitación en su párrafo, y la ficha nativa «Producto manual»
  (`productRecommendation`, modo `manual`) con foto y botón «Ver en Amazon».
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from app.modules.blog_autopublish.domain.article import (
    Article,
    Heading,
    Inline,
    Paragraph,
    ProductSection,
    Run,
)

BUTTON_TEXT = "Ver en Amazon"
PROS_LABEL = "Ventajas:"
CONS_LABEL = "A tener en cuenta:"


@dataclass(frozen=True)
class ProductAssets:
    """Lo que se ha conseguido de un producto: sin `affiliate_url` no hay ficha
    y sin `image_url` no hay foto (el artículo se queda en borrador)."""

    image_url: str | None = None
    affiliate_url: str | None = None
    reason: str | None = None  # motivo del H4 cuando el Markdown no lo trae


def _text(run: Run) -> dict:
    node: dict = {"type": "text", "text": run.text}
    marks = ([{"type": "bold"}] if run.bold else []) + ([{"type": "italic"}] if run.italic else [])
    if marks:
        node["marks"] = marks
    return node


def paragraph(runs: Inline) -> dict:
    return {"type": "paragraph", "attrs": {"textAlign": None}, "content": [_text(r) for r in runs]}


def _bold_paragraph(text: str) -> dict:
    return paragraph((Run(text, bold=True),))


def heading(level: int, text: str) -> dict:
    return {
        "type": "heading",
        "attrs": {"level": level, "textAlign": None},
        "content": [{"type": "text", "text": text, "marks": [{"type": "bold"}]}],
    }


def image(src: str, alt: str) -> dict:
    return {
        "type": "image",
        "attrs": {"src": src, "alt": alt, "align": "center", "width": "normal", "title": None, "height": None},
    }


def product_card(name: str, affiliate_url: str, image_url: str | None) -> dict:
    return {
        "type": "productRecommendation",
        "attrs": {
            "mode": "manual",
            "name": name,
            "note": None,
            "badge": None,
            "deal_id": None,
            "image_url": image_url,
            "button_text": BUTTON_TEXT,
            "affiliate_url": affiliate_url,
        },
    }


def _md_level_to_editor(level: int) -> int:
    # `##` → H3 y `###` o más → H4 (el H2 del editor no se usa en la plantilla).
    return 3 if level <= 2 else 4


def _product_nodes(product: ProductSection, assets: ProductAssets) -> list[dict]:
    reason = product.reason or assets.reason
    title = f"{product.name}: {reason}" if reason else product.name
    nodes = [heading(4, title)]
    if assets.image_url:
        nodes.append(image(assets.image_url, product.name))
    nodes.extend(paragraph(p.runs) for p in product.body)
    if product.pros:
        nodes.append(_bold_paragraph(PROS_LABEL))
        nodes.extend(paragraph(item) for item in product.pros)
    if product.cons:
        nodes.append(_bold_paragraph(CONS_LABEL))
        nodes.extend(paragraph(item) for item in product.cons)
    nodes.extend(paragraph(p.runs) for p in product.extra)
    if assets.affiliate_url:
        nodes.append(product_card(product.name, assets.affiliate_url, assets.image_url))
    return nodes


def build_document(article: Article, assets: Mapping[str, ProductAssets]) -> dict:
    """`assets` va por nombre de producto (`ProductSection.name`)."""
    content: list[dict] = []
    for block in article.blocks:
        if isinstance(block, Heading):
            content.append(heading(_md_level_to_editor(block.level), block.text))
        elif isinstance(block, Paragraph):
            content.append(paragraph(block.runs))
        elif isinstance(block, ProductSection):
            content.extend(_product_nodes(block, assets.get(block.name, ProductAssets())))
    return {"type": "doc", "content": content}
