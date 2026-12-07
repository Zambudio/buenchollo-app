"""Conversión de un `Article` al documento Tiptap del blog (lógica pura).

Replica la plantilla de los artículos publicados a mano («Mejores gafas de
realidad virtual de 2026 para jugar»):

- `##` del Markdown → H3 y `###` (producto) → H4, en negrita.
- Tras la intro, «Resumen rápido»: tabla con cada producto y por qué elegirlo
  (lectura rápida y candidata a fragmento destacado en Google).
- Por producto: H4 «Nombre: motivo», imagen centrada de ancho normal, análisis,
  «Ventajas:» y «A tener en cuenta:» en listas, y la ficha nativa «Producto
  manual» (`productRecommendation`, modo `manual`) con foto y botón «Ver en Amazon».
- Listas y tablas del Markdown como listas y tablas, y la conclusión dentro de
  un recuadro «Veredicto» (`callout`).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from app.modules.blog_autopublish.domain.article import (
    CONCLUSION_HEADING,
    Article,
    BulletList,
    Heading,
    Inline,
    Paragraph,
    ProductSection,
    Run,
    Table,
)

BUTTON_TEXT = "Ver en Amazon"
PROS_LABEL = "Ventajas:"
CONS_LABEL = "A tener en cuenta:"
SUMMARY_HEADING = "Resumen rápido: nuestra selección"
SUMMARY_COLUMNS = ("Modelo", "Por qué elegirlo")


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


def bullet_list(items: list[Inline] | tuple[Inline, ...], depths: tuple[int, ...] = ()) -> dict:
    """Con `depths`, cada ítem más hondo que el anterior abre una sublista dentro
    de él (`listItem` admite `paragraph block*`); un salto de más de un nivel
    se queda en el siguiente."""
    root: dict = {"type": "bulletList", "content": []}
    stack = [root]  # listas abiertas, de la raíz a la más honda
    for i, runs in enumerate(items):
        depth = depths[i] if i < len(depths) else 0
        while len(stack) - 1 > depth:
            stack.pop()
        if depth > len(stack) - 1 and stack[-1]["content"]:
            sublist: dict = {"type": "bulletList", "content": []}
            stack[-1]["content"][-1]["content"].append(sublist)
            stack.append(sublist)
        stack[-1]["content"].append({"type": "listItem", "content": [paragraph(runs)]})
    return root


def table(rows: list[tuple[Inline, ...]] | tuple[tuple[Inline, ...], ...]) -> dict:
    def cell(kind: str, runs: Inline) -> dict:
        content = [paragraph(runs)] if runs else [{"type": "paragraph", "attrs": {"textAlign": None}}]
        return {"type": kind, "attrs": {"colspan": 1, "rowspan": 1, "colwidth": None}, "content": content}

    return {
        "type": "table",
        "content": [
            {"type": "tableRow", "content": [cell("tableHeader" if i == 0 else "tableCell", c) for c in row]}
            for i, row in enumerate(rows)
        ],
    }


def callout(variant: str, content: list[dict]) -> dict:
    return {"type": "callout", "attrs": {"variant": variant}, "content": content}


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
        nodes.append(bullet_list(product.pros))
    if product.cons:
        nodes.append(_bold_paragraph(CONS_LABEL))
        nodes.append(bullet_list(product.cons))
    nodes.extend(paragraph(p.runs) for p in product.extra)
    if assets.affiliate_url:
        nodes.append(product_card(product.name, assets.affiliate_url, assets.image_url))
    return nodes


def summary_nodes(article: Article, assets: Mapping[str, ProductAssets]) -> list[dict]:
    """Tabla «Modelo / Por qué elegirlo» con los productos que llevan ficha
    (con enlace); con menos de dos no aporta nada y no se pone."""
    rows = []
    for product in article.products:
        product_assets = assets.get(product.name, ProductAssets())
        reason = product.reason or product_assets.reason
        if product_assets.affiliate_url and reason:
            rows.append(((Run(product.name, bold=True),), (Run(reason[:1].upper() + reason[1:]),)))
    if len(rows) < 2:
        return []
    header = tuple((Run(title),) for title in SUMMARY_COLUMNS)
    return [heading(3, SUMMARY_HEADING), table([header, *rows])]


def _block_node(block: Paragraph | BulletList | Table) -> dict:
    if isinstance(block, Paragraph):
        return paragraph(block.runs)
    if isinstance(block, BulletList):
        return bullet_list(block.items, block.depths)
    return table(block.rows)


def build_document(article: Article, assets: Mapping[str, ProductAssets]) -> dict:
    """`assets` va por nombre de producto (`ProductSection.name`). El resumen
    rápido va tras la intro (antes del primer encabezado) y los párrafos de la
    conclusión, dentro del recuadro «Veredicto». El `callout` del editor solo
    admite párrafos: una lista o tabla de la conclusión cierra el recuadro y va
    detrás."""
    content: list[dict] = []
    summary = summary_nodes(article, assets)
    verdict: list[dict] | None = None
    for block in article.blocks:
        if isinstance(block, (Heading, ProductSection)):
            content.extend(summary)
            summary = []
            verdict = None
        if isinstance(block, Heading):
            content.append(heading(_md_level_to_editor(block.level), block.text))
            if block.text == CONCLUSION_HEADING:
                verdict = []
                content.append(callout("verdict", verdict))
        elif isinstance(block, ProductSection):
            content.extend(_product_nodes(block, assets.get(block.name, ProductAssets())))
        elif isinstance(block, Paragraph) and verdict is not None:
            verdict.append(paragraph(block.runs))
        else:
            verdict = None
            content.append(_block_node(block))
    content.extend(summary)
    content = [n for n in content if not (n["type"] == "callout" and not n["content"])]
    return {"type": "doc", "content": content}
