"""Quitar del artículo los productos que no están en Amazon.es (lógica pura).

Regla del dueño: un producto sin coincidencia clara en Amazon.es se quita
(su sección y sus menciones en el resto del texto) y el artículo se publica con
los demás. Aquí se localizan los fragmentos que hay que reescribir; la
reescritura mínima la hace la IA y se vuelve a aplicar con `apply_rewrites`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

from app.modules.blog_autopublish.domain.article import (
    Article,
    BulletList,
    Inline,
    Paragraph,
    ProductSection,
    Table,
    normalize_key,
    parse_inline,
)

MIN_PRODUCTS = 2

_NUMBER_WORDS = {
    2: "dos", 3: "tres", 4: "cuatro", 5: "cinco", 6: "seis",
    7: "siete", 8: "ocho", 9: "nueve", 10: "diez",
}


def to_markdown(runs: Inline) -> str:
    parts = []
    for run in runs:
        text = run.text
        if run.bold:
            text = f"**{text}**"
        elif run.italic:
            text = f"*{text}*"
        parts.append(text)
    return "".join(parts)


def section_markdown(section: ProductSection) -> str:
    """La sección de un producto en Markdown (para los prompts)."""
    lines = [f"### {section.heading}", ""]
    lines += [to_markdown(p.runs) + "\n" for p in section.body]
    lines += ["**Ventajas:**"] + [f"- {to_markdown(item)}" for item in section.pros]
    lines += ["", "**A tener en cuenta:**"] + [f"- {to_markdown(item)}" for item in section.cons]
    return "\n".join(lines)


def _words(text: str) -> list[str]:
    return [w for w in re.split(r"[^a-z0-9]+", normalize_key(text)) if w]


def mention_terms(removed: list[str], kept: list[str]) -> list[list[str]]:
    """Secuencias de palabras que delatan una mención a un producto quitado:
    el nombre completo, el nombre sin marca, la marca sola si ningún producto
    que se queda la comparte y sus códigos con cifras que no tenga otro
    («Anker 20000mAh 87W» cuando se queda el «Anker Zolo»)."""
    kept_brands = {_words(name)[0] for name in kept if _words(name)}
    kept_words = {w for name in kept for w in _words(name)}
    terms: list[list[str]] = []
    for name in removed:
        words = _words(name)
        if not words:
            continue
        terms.append(words)
        if len(words) > 1:
            terms.append(words[1:])
        if words[0] not in kept_brands:
            terms.append(words[:1])
        terms += [[w] for w in words[1:] if any(c.isdigit() for c in w) and w not in kept_words]
    return terms


def mentions(text: str, terms: list[list[str]], count_word: str | None) -> bool:
    words = _words(text)
    if count_word and count_word in words:
        return True
    for term in terms:
        size = len(term)
        if any(words[i:i + size] == term for i in range(len(words) - size + 1)):
            return True
    return False


@dataclass(frozen=True)
class Slot:
    """Dónde está un fragmento a reescribir: (`block`, i) es un párrafo suelto;
    (`list`, i, j) un ítem de una lista suelta; (`body`|`pros`|`cons`|`extra`, i, j) un párrafo o ítem de un producto; y
    (`meta`, campo) el extracto o la descripción SEO."""

    kind: str
    index: int | str
    item: int = -1


def swap_tag(tags: list[str], old: str, new: str | None) -> list[str]:
    """El tag con el nombre de un producto cambiado pasa al nuevo (o se quita)."""
    key = normalize_key(old)
    return [t for t in ((new if normalize_key(tag) == key else tag) for tag in tags) if t]


MAX_NAME_WORDS = 5
MAX_MODEL_NAME_WORDS = 8
_PARTICLES = {"a", "al", "con", "de", "del", "el", "en", "la", "las", "los", "para", "por", "sin", "y", "-", "–", "|"}


def short_name(name: str, model: str = "") -> str:
    """Marca + modelo: la IA a veces devuelve el título entero de Amazon. No se corta por
    medio del modelo que da Amazon («Logitech G PRO X SUPERLIGHT 2»); lo que siga («Ratón … Negro»), sí."""
    words = name.split()
    if len(words) <= MAX_NAME_WORDS:
        return name
    known = set(_words(model)) - _PARTICLES
    stop = 4
    while stop < min(len(words), MAX_MODEL_NAME_WORDS) and known & set(_words(words[stop])):
        stop += 1
    words = words[:stop]
    # «SwitchBot Monitor Calidad del» no es un nombre: fuera la partícula final.
    while len(words) > 1 and words[-1].lower() in _PARTICLES:
        words.pop()
    return " ".join(words)


def drop_tables_mentioning(article: Article, names: list[str]) -> Article:
    """Una tabla del Markdown que nombra un producto quitado o sustituido se
    quita entera: la IA no reescribe celdas y el resumen rápido ya la cubre."""
    kept = [p.name for p in article.products if p.name not in names]
    terms = mention_terms(names, kept)

    def stale(table: Table) -> bool:
        return any(mentions(to_markdown(cell), terms, None) for row in table.rows for cell in row)

    blocks = [b for b in article.blocks if not (isinstance(b, Table) and stale(b))]
    return Article(title=article.title, meta=article.meta, blocks=blocks)


def prune(article: Article, removed: list[str]) -> Article:
    article = drop_tables_mentioning(article, removed)
    blocks = [b for b in article.blocks if not (isinstance(b, ProductSection) and b.name in removed)]
    tags = article.meta.tags
    for name in removed:
        tags = swap_tag(tags, name, None)
    return Article(title=article.title, meta=replace(article.meta, tags=tags), blocks=blocks)


def fragments_to_rewrite(article: Article, removed: list[str], old_count: int) -> list[tuple[Slot, str]]:
    """Fragmentos del artículo ya podado que aún nombran un producto quitado
    o el recuento antiguo («cuatro modelos»)."""
    kept = [p.name for p in article.products]
    terms = mention_terms(removed, kept)
    count_word = _NUMBER_WORDS.get(old_count)
    found: list[tuple[Slot, str]] = []

    def check(slot: Slot, runs: Inline) -> None:
        text = to_markdown(runs)
        if mentions(text, terms, count_word):
            found.append((slot, text))

    for i, block in enumerate(article.blocks):
        if isinstance(block, Paragraph):
            check(Slot("block", i), block.runs)
        elif isinstance(block, BulletList):
            for j, runs in enumerate(block.items):
                check(Slot("list", i, j), runs)
        elif isinstance(block, ProductSection):
            for kind, items in (
                ("body", [p.runs for p in block.body]),
                ("pros", block.pros),
                ("cons", block.cons),
                ("extra", [p.runs for p in block.extra]),
            ):
                for j, runs in enumerate(items):
                    check(Slot(kind, i, j), runs)
    for field in ("excerpt", "seo_description"):
        value = getattr(article.meta, field)
        if value and mentions(value, terms, count_word):
            found.append((Slot("meta", field), value))
    return found


def apply_rewrites(article: Article, rewrites: list[tuple[Slot, str]]) -> Article:
    """Aplica los textos nuevos; un texto vacío elimina el fragmento."""
    blocks = list(article.blocks)
    meta = replace(article.meta)
    drops: set[tuple] = set()
    for slot, text in rewrites:
        text = text.strip()
        if slot.kind == "meta":
            setattr(meta, slot.index, text or getattr(meta, slot.index))
            continue
        if not text:
            drops.add((slot.kind, slot.index, slot.item))
            continue
        runs = parse_inline(text)
        if slot.kind == "block":
            blocks[slot.index] = Paragraph(runs)
            continue
        if slot.kind == "list":
            items = list(blocks[slot.index].items)
            items[slot.item] = runs
            blocks[slot.index] = replace(blocks[slot.index], items=tuple(items))
            continue
        section: ProductSection = blocks[slot.index]
        target = {"body": section.body, "pros": section.pros, "cons": section.cons, "extra": section.extra}[slot.kind]
        target[slot.item] = Paragraph(runs) if slot.kind in ("body", "extra") else runs

    for i, block in enumerate(blocks):
        if isinstance(block, BulletList):
            kept = [j for j in range(len(block.items)) if ("list", i, j) not in drops]
            blocks[i] = BulletList(tuple(block.items[j] for j in kept), tuple(block.depth(j) for j in kept))
        if isinstance(block, ProductSection):
            block.body = [p for j, p in enumerate(block.body) if ("body", i, j) not in drops]
            block.pros = [p for j, p in enumerate(block.pros) if ("pros", i, j) not in drops]
            block.cons = [p for j, p in enumerate(block.cons) if ("cons", i, j) not in drops]
            block.extra = [p for j, p in enumerate(block.extra) if ("extra", i, j) not in drops]
    blocks = [
        b for i, b in enumerate(blocks)
        if ("block", i, -1) not in drops and not (isinstance(b, BulletList) and not b.items)
    ]
    return Article(title=article.title, meta=meta, blocks=blocks)
