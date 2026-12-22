"""Tipo de producto de un artículo según Amazon (lógica pura): qué categorías y
qué palabras del título comparten los resultados de buscar su tema.

Un sustituto tiene que cumplir las dos cosas. La categoría sola no basta (Amazon
mete los limpiacristales en «Robots aspiradores») y el título tampoco (un medidor
de CO₂ se anuncia como «Estacion Meteorologica»). Sin un tipo claro no hay
sustituto: se quita el producto, que es lo que pide el dueño."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

from app.modules.blog_autopublish.domain.article import normalize_key
from app.modules.blog_autopublish.domain.ports import AmazonCandidate

MIN_RESULTS = 3
# Una categoría cuenta si la comparten al menos estos resultados…
CATEGORY_SHARE = 0.4
# … y una palabra del tema es obligatoria si está en casi todos los títulos.
WORD_SHARE = 0.7
_STOPWORDS = {"con", "del", "las", "los", "para", "por", "sin", "una"}


def _stems(text: str) -> set[str]:
    """Palabras sin tildes ni plural: «estaciones» y «estación» son la misma."""
    words = re.split(r"[^a-z0-9]+", normalize_key(text))
    return {re.sub(r"(?:es|s)$", "", word) if len(word) > 4 else word for word in words if len(word) > 2 and word not in _STOPWORDS}


@dataclass(frozen=True)
class ProductType:
    categories: frozenset[str]
    words: frozenset[str]

    def matches(self, candidate: AmazonCandidate) -> bool:
        return bool(self.categories & candidate.categories) and self.words <= _stems(candidate.title)


def infer_type(topic: str, results: list[AmazonCandidate]) -> ProductType | None:
    """`results`: lo que devuelve Amazon al buscar el tema del artículo."""
    if len(results) < MIN_RESULTS:
        return None
    categories = Counter(category for r in results for category in r.categories)
    shared = frozenset(c for c, n in categories.items() if n >= CATEGORY_SHARE * len(results))
    titles = [_stems(r.title) for r in results]
    words = frozenset(w for w in _stems(topic) if sum(w in t for t in titles) >= WORD_SHARE * len(titles))
    return ProductType(shared, words) if shared and words else None
