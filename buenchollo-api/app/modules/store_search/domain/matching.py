"""¿Lo que devuelve una tienda es lo que se busca? Regla prudente: ante la duda, no.

Parte de la regla del buscador de chollos (todas las palabras, modelos y capacidades
exactos, ADR-030) y además descarta otra versión del mismo modelo (S25 ≠ S25 Ultra),
los accesorios «para» ese producto y los equipos que solo lo llevan dentro. Nunca
agrupa: cada artículo se enseña con su propio título.
"""

import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass

from app.core.text import normalize
from app.modules.deal_autopilot.domain.identity import display_title
from app.modules.deal_autopilot.domain.rules import is_accessory
from app.modules.deals.domain.text_search import VARIANTS, suggest_corrections, terms

_VERSIONS = VARIANTS | frozenset("active classic edge flip fold ultimate".split())
# Tipos de producto con muchos nombres: si ninguna ficha usa el que han escrito, no cuenta.
GENERIC_WORDS = frozenset(
    "altavoz cascos grafica laptop movil moviles notebook ordenador pantalla portatil raton reloj smartphone "
    "smartwatch tablet tele telefono television televisor tv".split()
)
_ACCESSORY_CATEGORY = re.compile(r"^(?:accesorios?|cables ?accesorios|carcasas y docks|fundas|protectores|soportes)\b")
_FOR = re.compile(r" (?:para|compatibles?|for) ")
_SYSTEM = re.compile(
    r"\b(?:portatiles|p cs|coolpc|icue certified|pack hardware|laptop|notebook|ordenador|mini pc|portatil gaming|"
    r"pc (?:gaming|gamer|sobremesa))\b"
)
_SYSTEM_WORDS = frozenset("coolpc laptop notebook ordenador ordenadores pc portatil portatiles sobremesa torre".split())
_NAME_WORDS = 4
# «1TB», «65w» o «27» son medidas; «s25», «990» o «1000xm5», modelos.
_MEASURE = re.compile(r"[0-9]{1,2}|[0-9.]+(?:gb|tb|mb|w|hz|mah|mm|cm|mp|k|g)")
_THOUSAND_GB = re.compile(r"\b([1-8])(?:000|024) ?gb\b")
_GLUED = re.compile(r"[a-z0-9]+")


@dataclass(frozen=True)
class Article:
    title: str
    brand: str = ""
    category: str = ""


class _Query:
    def __init__(self, text: str, corrections: dict[str, list[str]] | None, ignored: Collection[str]) -> None:
        text = _normalize(text)
        kept = " ".join(word for word in text.split() if word not in ignored) or text
        self.terms = [(token, re.compile(pattern)) for token, pattern in terms(kept, corrections)]
        words = text.split()
        self._words = frozenset(words)
        self._compact = "".join(words)
        self._wants_accessory = is_accessory(text)
        self._wants_system = not _SYSTEM_WORDS.isdisjoint(words)

    def accepts(self, article: Article) -> bool:
        title, brand, category = _normalize(article.title), normalize(article.brand), normalize(article.category)
        # «Almacenamiento HDD y SSD» no dice cuál de los dos es.
        everything = f"{title} {brand} {category.replace('hdd y ssd', '')}"
        for token, pattern in self.terms:
            if not any(self._same_version(token, everything, m.end()) for m in pattern.finditer(everything)):
                return False

        own = [pattern for _, pattern in self.terms if not pattern.search(brand)]
        if not own:
            return True  # solo han buscado la marca
        name = _without(title, brand)
        if not self._wants_accessory:
            if _ACCESSORY_CATEGORY.match(category) or is_accessory(article.title.split(" con ")[0]):
                return False
            head = _FOR.split(f" {name} ")[0]
            if head.strip() and head.strip() != name and not any(p.search(head) for p in own):
                return False
        if not self._wants_system and not self._models_in(_normalize(display_title(article.title))):
            return False
        if not self._wants_system and _SYSTEM.search(f"{category} {_FOR.split(title)[0]}"):
            start = " ".join(name.split()[:_NAME_WORDS])
            return any(p.search(start) for p in own)
        return True

    def _models_in(self, name: str) -> bool:
        """El modelo va en el nombre, no entre las características: hay auriculares ULT
        Wear que anuncian «WH-1000XM5 procesador»."""
        return all(
            pattern.search(name) for token, pattern in self.terms
            if any(char.isdigit() for char in token) and not _MEASURE.fullmatch(token)
        )

    def _same_version(self, token: str, text: str, end: int) -> bool:
        """Tras un modelo o un número no puede venir algo que lo cambie («Ti», «Ultra», «X3D»)."""
        if not any(char.isdigit() for char in token) and token not in VARIANTS:
            return True
        glued = _GLUED.match(text, end)
        suffix = glued.group() if glued else ""
        if suffix and not self._harmless(token, suffix):
            return False
        following = text[end + len(suffix):].split(maxsplit=1)
        return not following or following[0] not in _VERSIONS or following[0] in self._words

    def _harmless(self, token: str, suffix: str) -> bool:
        if f"{token}{suffix}" in self._compact or suffix in ("gb", "tb", "mb", "hz", "w", "mm", "cm", "mah"):
            return True
        # Referencias largas de fabricante: S32DG702 y S32DG702EU son el mismo artículo.
        return len(token) >= 7 and sum(char.isalpha() for char in token) >= 2


def _normalize(text: str) -> str:
    return _THOUSAND_GB.sub(r"\1tb", normalize(text))


def _without(title: str, brand: str) -> str:
    drop = set(brand.split())
    return " ".join(word for word in title.split() if word not in drop)


def matching_articles(
    query: str,
    articles: Sequence[Article],
    corrections: dict[str, list[str]] | None = None,
    ignored: Collection[str] = (),
) -> list[Article]:
    """Los artículos que son lo que se busca, en el mismo orden."""
    wanted = _Query(query, corrections, ignored)
    return [article for article in articles if wanted.accepts(article)]


def relaxations(query: str, vocabulary: set[str]) -> tuple[dict[str, list[str]], set[str]]:
    """Correcciones de erratas y nombres genéricos que se pueden ignorar, según las
    palabras que sí usa la tienda."""
    corrections = suggest_corrections(query, vocabulary)
    return corrections, {
        word for word in normalize(query).split()
        if word in GENERIC_WORDS and word not in vocabulary and word not in corrections
    }


def words_of(articles: Sequence[Article]) -> set[str]:
    return {word for a in articles for word in normalize(f"{a.title} {a.brand}").split()}
