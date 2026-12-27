"""Lectura del Markdown de un artículo de Drive (lógica pura).

Admite los dos formatos que llegan a «Sin publicar»:

- ChatGPT: `[ChatGPT] - <título>.md`, productos como `### Nombre` y un enlace
  `[texto](MARCADOR_AFILIADO_AMAZON_ES_<MODELO>)` al final de cada uno.
- Claude (más antiguo): `articulo.md`, productos como `### Nombre: motivo` y una
  línea «Comprobar precio actual en Amazon» sin enlace.

Ambos empiezan con la «Ficha Técnica / Metadatos», siguen con `# Título`, la
intro, secciones `##` y un `###` por producto con «Ventajas» y «A tener en
cuenta». Todo lo que va desde «## Recursos gráficos» no se publica.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Run:
    """Trozo de texto con sus marcas (negrita/cursiva)."""

    text: str
    bold: bool = False
    italic: bool = False


Inline = tuple[Run, ...]


@dataclass(frozen=True)
class Heading:
    level: int  # nivel en el Markdown (2 = ##, 3 = ###)
    text: str


@dataclass(frozen=True)
class Paragraph:
    runs: Inline


@dataclass(frozen=True)
class BulletList:
    """Ítems en orden; `depths[i]` es el nivel de anidado del ítem i (0 = raíz).
    Sin `depths`, todos en la raíz."""

    items: tuple[Inline, ...]
    depths: tuple[int, ...] = ()

    def depth(self, index: int) -> int:
        return self.depths[index] if index < len(self.depths) else 0


@dataclass(frozen=True)
class Table:
    """Tabla del Markdown: la primera fila es la cabecera."""

    rows: tuple[tuple[Inline, ...], ...]


@dataclass
class ProductSection:
    name: str
    reason: str | None
    body: list[Paragraph] = field(default_factory=list)
    pros: list[Inline] = field(default_factory=list)
    cons: list[Inline] = field(default_factory=list)
    extra: list[Paragraph] = field(default_factory=list)

    @property
    def heading(self) -> str:
        return f"{self.name}: {self.reason}" if self.reason else self.name


Block = Heading | Paragraph | BulletList | Table | ProductSection


@dataclass
class ArticleMeta:
    seo_title: str | None = None
    seo_description: str | None = None
    slug: str | None = None
    excerpt: str | None = None
    category: str | None = None
    tags: list[str] = field(default_factory=list)
    cover_alt: str | None = None
    og_image: str | None = None


@dataclass
class Article:
    title: str
    meta: ArticleMeta
    blocks: list[Block]

    @property
    def products(self) -> list[ProductSection]:
        return [b for b in self.blocks if isinstance(b, ProductSection)]


class ArticleParseError(ValueError):
    """El Markdown no tiene la estructura mínima (título)."""


# ── utilidades ─────────────────────────────────────────────────────────────

def normalize_key(text: str) -> str:
    """Minúsculas, sin tildes, sin `*`, `:` ni espacios sobrantes."""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"[*_`]", "", text).strip().rstrip(":").strip()
    return re.sub(r"\s+", " ", text.lower())


_ESCAPED = re.compile(r"\\([\\`*_{}\[\]()#+\-.!>])")


def _unescape_if_needed(text: str) -> str:
    # Algunas exportaciones (Google Docs) escapan todo el Markdown: \*\*, \#…
    if "\\*\\*" in text or "\\#" in text:
        return _ESCAPED.sub(r"\1", text)
    return text


# ── texto en línea ─────────────────────────────────────────────────────────

_LINK = re.compile(r"!?\[([^\]]*)\]\(([^)]*)\)")
_EMPHASIS = re.compile(r"\*\*(.+?)\*\*|(?<![\w*])\*(?![\s*])(.+?)(?<![\s*])\*(?![\w*])")


def strip_links(text: str) -> str:
    """Los enlaces se quedan en su texto: el de compra va en la ficha."""
    return _LINK.sub(lambda m: m.group(1), text)


def parse_inline(text: str) -> Inline:
    text = re.sub(r"\s+", " ", strip_links(text)).strip()
    runs: list[Run] = []
    pos = 0
    for match in _EMPHASIS.finditer(text):
        if match.start() > pos:
            runs.append(Run(text[pos:match.start()]))
        if match.group(1) is not None:
            runs.append(Run(match.group(1), bold=True))
        else:
            runs.append(Run(match.group(2), italic=True))
        pos = match.end()
    if pos < len(text):
        runs.append(Run(text[pos:]))
    merged: list[Run] = []
    for run in runs:
        if not run.text:
            continue
        if merged and (merged[-1].bold, merged[-1].italic) == (run.bold, run.italic):
            merged[-1] = Run(merged[-1].text + run.text, run.bold, run.italic)
        else:
            merged.append(run)
    return tuple(merged)


def plain(runs: Inline) -> str:
    return "".join(r.text for r in runs).strip()


# ── metadatos ──────────────────────────────────────────────────────────────

_META_LINE = re.compile(r"^\s*[*\-+]\s*\*\*(.+?)\*\*\s*:?\s*(.*)$")


def _meta_value(raw: str) -> str | None:
    value = strip_links(raw).strip().strip("`").strip()
    value = re.sub(r"^\*\*|\*\*$", "", value).strip()
    return value or None


def parse_meta(lines: list[str]) -> ArticleMeta:
    meta = ArticleMeta()
    for line in lines:
        match = _META_LINE.match(line)
        if not match:
            continue
        key = normalize_key(match.group(1))
        value = _meta_value(match.group(2))
        if value is None:
            continue
        if key.startswith("titulo seo") or key == "meta title":
            meta.seo_title = value
        elif key.startswith("descripcion seo") or key.startswith("meta descripcion"):
            meta.seo_description = value
        elif "slug" in key:
            meta.slug = value.strip("/").split("/")[-1] or None
        elif key.startswith("extracto") or key.startswith("resumen"):
            meta.excerpt = value
        elif key.startswith("categoria"):
            meta.category = value
        elif key.startswith("tags") or key.startswith("etiquetas"):
            meta.tags = [t.strip() for t in value.split(",") if t.strip()]
        elif key.startswith("alt"):
            meta.cover_alt = value
        elif "open graph" in key:
            meta.og_image = value
    return meta


# ── bloques ────────────────────────────────────────────────────────────────

_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_LIST_ITEM = re.compile(r"^(?:[-*+]|\d+[.)])\s+(.*)$")
_RULE = re.compile(r"^(?:-{3,}|\*{3,}|_{3,})$")
_TABLE_ROW = re.compile(r"^\|.*\|$")
_TABLE_SEPARATOR = re.compile(r"^\|[\s:|-]+\|$")

_PROS_LABELS = {"ventajas", "pros", "lo mejor", "puntos fuertes", "a favor"}
_CONS_LABELS = {
    "a tener en cuenta", "desventajas", "contras", "inconvenientes",
    "lo peor", "puntos debiles", "en contra", "limitaciones",
}
_CTA = re.compile(r"^(comprobar|ver|consultar|mirar|revisar)\b.*\b(precio|disponibilidad|amazon|oferta)\b", re.I)
_UNPUBLISHED_SECTION = re.compile(r"^recursos graficos")
CONCLUSION_HEADING = "Conclusión: veredicto BuenChollo Tech"


@dataclass(frozen=True)
class _Token:
    kind: str  # "h" | "p" | "li" | "row" | "end" (línea en blanco tras una fila: cierra la tabla)
    text: str
    level: int = 0  # "h": nivel del encabezado; "li": sangrado en espacios


def _tokenize(lines: list[str]) -> list[_Token]:
    tokens: list[_Token] = []
    buffer: list[str] = []

    def flush() -> None:
        if buffer:
            tokens.append(_Token("p", " ".join(buffer)))
            buffer.clear()

    for line in lines:
        stripped = line.strip()
        if not stripped or _RULE.match(stripped):
            flush()
            if tokens and tokens[-1].kind == "row":
                tokens.append(_Token("end", ""))
            continue
        if _TABLE_ROW.match(stripped):
            flush()
            if not _TABLE_SEPARATOR.match(stripped):
                tokens.append(_Token("row", stripped))
            continue
        heading = _HEADING.match(stripped)
        if heading:
            flush()
            tokens.append(_Token("h", heading.group(2), len(heading.group(1))))
            continue
        item = _LIST_ITEM.match(stripped)
        if item:
            flush()
            indent = line.expandtabs(4)
            tokens.append(_Token("li", item.group(1), len(indent) - len(indent.lstrip())))
            continue
        buffer.append(stripped)
    flush()
    return tokens


def _label(token: _Token) -> str | None:
    if token.kind != "p":
        return None
    key = normalize_key(strip_links(token.text))
    if key in _PROS_LABELS:
        return "pros"
    if key in _CONS_LABELS:
        return "cons"
    return None


def _is_cta(token: _Token, *, in_product: bool = True) -> bool:
    """Línea de compra («Comprobar precio actual», enlace marcador…): sobra,
    el enlace va en la ficha. Fuera de un producto solo cuenta si es un enlace
    suelto, para no comerse texto del autor."""
    text = token.text.strip()
    if _LINK.fullmatch(text) or "MARCADOR_AFILIADO" in text or "ENLACE DE AFILIADO" in text.upper():
        return True
    bare = strip_links(text).strip("[]*_ ")
    return in_product and len(bare) < 90 and bool(_CTA.match(bare))


_TRAILING_CTA = re.compile(
    r"(?:(?<=[.!?])|^)\s*\[?\**(?:comprobar|ver|consultar|mirar|revisar)\b[^.!?]{0,60}\b(?:precio|disponibilidad|amazon|oferta)\b[^.!?]{0,40}[.!]?\**\]?\s*$",
    re.I,
)


def _strip_trailing_cta(text: str) -> str:
    """«…amortiza su precio. Comprobar precio actual en Amazon.»: la llamada a
    la compra pegada al final de un párrafo también sobra."""
    stripped = _TRAILING_CTA.sub("", text)
    return stripped if stripped.strip() else text


def _is_affiliate_disclosure(token: _Token) -> bool:
    key = normalize_key(strip_links(token.text))
    return "enlaces de afiliado" in key and "comision" in key


# Siglas que en un motivo siempre van en mayúsculas. Sin las que también son
# palabras en español («va» es un panel y un verbo).
_ACRONYMS = re.compile(
    r"(?<!\w)(?:qd-oled|w?oled|qled|amoled|lcd|led|ips|uw?qhd|wqhd|qhd|fhd|uhd|hdr\d*|[48]k|rgb|usb(?:-[abc])?|hdmi"
    r"|ssd|hdd|nas|nvme|pcie|gps|nfc|anc|enc|kvm|poe|ia|pc|tv)(?!\w)",
    re.I,
)
_ACRONYM_SPELLING = {"nvme": "NVMe", "pcie": "PCIe", "poe": "PoE"}
# Nombres propios con los que puede empezar un motivo.
_PROPER = {"alexa", "android", "apple", "bluetooth", "google", "matter", "thread", "windows", "zigbee"}


def tidy_reason(text: str) -> str:
    """El motivo, con minúscula inicial y las siglas y nombres propios bien escritos."""
    text = _ACRONYMS.sub(lambda m: _ACRONYM_SPELLING.get(m[0].lower(), m[0].upper()), text.strip())
    first = re.match(r"\w*", text)[0]
    if first.lower() in _PROPER or not (first[1:].islower() or len(first) == 1):
        return text
    return text[:1].lower() + text[1:]


_TRAILING_PARENTHESIS = re.compile(r"^(.*\S)\s*\(([^()]+)\)$")
# «la puerta de entrada», «para exigentes», «gama alta»: opinan sobre el producto.
_OPINION = re.compile(r"^(?:el|la|los|las|lo|un|una|para|ideal|gama)\s", re.I)
# «la versión infantil», «el modelo grande»: dicen cuál es.
_IDENTIFIES = re.compile(r"\d|\b(?:version|modelo|edicion|generacion|gen|talla|tamano|serie|pack|kit)\b")


def _split_parenthesis(name: str) -> tuple[str, str | None]:
    """Separa un paréntesis final que opina («LG 27GR95QE-B (el salto a OLED)»). El que
    identifica el modelo («(Gen 2)», «(2 TB)», «(sin Ray-Ban)») es parte del nombre; ante la
    duda, también. Y si delante solo queda la marca, no basta para buscar el producto."""
    match = _TRAILING_PARENTHESIS.match(name)
    if (
        match
        and len(match[1].split()) > 1
        and _OPINION.match(match[2])
        and not _IDENTIFIES.search(normalize_key(match[2]))
    ):
        return match[1], match[2]
    return name, None


def _split_name(heading: str, keep_parenthesis: bool = False) -> tuple[str, str | None]:
    text = plain(parse_inline(heading))
    reason = ""
    for sep in (":", " — ", " – "):
        if sep in text:
            text, reason = (part.strip() for part in text.split(sep, 1))
            break
    name, opinion = (text, None) if keep_parenthesis else _split_parenthesis(text)
    return name, tidy_reason(reason or opinion or "") or None


def _product(heading: str, tokens: list[_Token], keep_parenthesis: bool) -> ProductSection:
    name, reason = _split_name(heading, keep_parenthesis)
    section = ProductSection(name=name, reason=reason)
    target: str = "body"
    for token in tokens:
        label = _label(token)
        if label:
            target = label
            continue
        if _is_cta(token) or token.kind in ("row", "end"):
            continue
        runs = parse_inline(_strip_trailing_cta(token.text))
        if not runs:
            continue
        if target == "body":
            section.body.append(Paragraph(runs))
            continue
        items = section.pros if target == "pros" else section.cons
        if token.kind == "p" and items:
            section.extra.append(Paragraph(runs))
        else:
            items.append(runs)
    return section


def _segments(tokens: list[_Token]) -> list[tuple[_Token | None, list[_Token]]]:
    segments: list[tuple[_Token | None, list[_Token]]] = [(None, [])]
    for token in tokens:
        if token.kind == "h":
            segments.append((token, []))
        else:
            segments[-1][1].append(token)
    return segments


def parse_article(markdown: str) -> Article:
    text = _unescape_if_needed(markdown.replace("\r\n", "\n").replace("\r", "\n").lstrip("﻿"))
    lines = text.split("\n")
    title_index = next(
        (i for i, line in enumerate(lines) if (m := _HEADING.match(line.strip())) and len(m.group(1)) == 1),
        None,
    )
    if title_index is None:
        raise ArticleParseError("El Markdown no tiene título (`# Título`)")
    title = plain(parse_inline(_HEADING.match(lines[title_index].strip()).group(2)))
    meta = parse_meta(lines[:title_index])

    body = lines[title_index + 1:]
    for i, line in enumerate(body):
        heading = _HEADING.match(line.strip())
        if heading and _UNPUBLISHED_SECTION.match(normalize_key(heading.group(2))):
            body = body[:i]
            break

    def is_product(heading: _Token | None, tokens: list[_Token]) -> bool:
        return heading is not None and heading.level >= 3 and any(_label(t) == "pros" for t in tokens)

    segments = _segments(_tokenize(body))
    names = Counter(normalize_key(_split_name(h.text)[0]) for h, tokens in segments if is_product(h, tokens))
    blocks: list[Block] = []
    for heading, tokens in segments:
        if is_product(heading, tokens):
            # «Xbox Series (la digital)» y «Xbox Series (la de disco)»: sin el paréntesis serían el mismo.
            repeated = names[normalize_key(_split_name(heading.text)[0])] > 1
            blocks.append(_product(heading.text, tokens, repeated))
            continue
        if heading is not None:
            text = plain(parse_inline(heading.text))
            if normalize_key(text).startswith(("conclusion", "veredicto")):
                text = CONCLUSION_HEADING
            blocks.append(Heading(heading.level, text))
        blocks.extend(_section_blocks(tokens))
    return Article(title=title, meta=meta, blocks=blocks)


def _cells(row: str) -> tuple[Inline, ...]:
    return tuple(parse_inline(cell.strip()) for cell in row.strip().strip("|").split("|"))


def _section_blocks(tokens: list[_Token]) -> list[Block]:
    """Párrafos, listas (ítems seguidos) y tablas (filas seguidas) de una sección."""
    blocks: list[Block] = []
    items: list[Inline] = []
    depths: list[int] = []
    indents: list[int] = []  # sangrado de cada nivel abierto de la lista
    rows: list[tuple[Inline, ...]] = []

    def flush() -> None:
        if items:
            blocks.append(BulletList(tuple(items), tuple(depths)))
            items.clear()
            depths.clear()
            indents.clear()
        if rows:
            # Todas las filas a la anchura de la más ancha: nunca se pierde una celda.
            width = max(len(r) for r in rows)
            blocks.append(Table(tuple(r + ((),) * (width - len(r)) for r in rows)))
            rows.clear()

    def item_depth(indent: int) -> int:
        while indents and indent < indents[-1]:
            indents.pop()
        if not indents or indent > indents[-1]:
            indents.append(indent)
        return len(indents) - 1

    for token in tokens:
        if token.kind == "end":
            flush()
            continue
        if token.kind == "row":
            if items:
                flush()
            rows.append(_cells(token.text))
            continue
        if _is_cta(token, in_product=False) or _is_affiliate_disclosure(token):
            continue
        runs = parse_inline(token.text)
        if not runs:
            continue
        if token.kind == "li":
            if rows:
                flush()
            items.append(runs)
            depths.append(item_depth(token.level))
            continue
        flush()
        blocks.append(Paragraph(runs))
    flush()
    return blocks
