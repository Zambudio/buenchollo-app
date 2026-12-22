"""Tipo de producto de un artículo según Amazon (lógica pura): la categoría que
domina en los resultados de buscar su tema y las palabras que comparten sus títulos.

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
# La categoría del tipo es una sola: la tienen al menos estos resultados…
CATEGORY_SHARE = 0.6
# … y ninguna otra reúne, entre los que no la tienen, más de esta parte de los suyos.
RIVAL_SHARE = 0.5
# Una palabra del tema es obligatoria si está en casi todos los títulos.
WORD_SHARE = 0.7
_STOPWORDS = {"con", "del", "las", "los", "para", "por", "sin", "una"}


def _stems(text: str) -> set[str]:
    """Palabras sin tildes ni plural: «estaciones» y «estación» son la misma."""
    words = re.split(r"[^a-z0-9]+", normalize_key(text))
    return {re.sub(r"(?:es|s)$", "", word) if len(word) > 4 else word for word in words if len(word) > 2 and word not in _STOPWORDS}


@dataclass(frozen=True)
class ProductType:
    category: str
    words: frozenset[str]

    def matches(self, candidate: AmazonCandidate) -> bool:
        return self.category in candidate.categories and self.words <= _stems(candidate.title)


def _dominant_category(results: list[AmazonCandidate]) -> str | None:
    """La única categoría que domina, o `None` si hay empate o dos tipos mezclados."""
    ranking = Counter(c for r in results for c in r.categories).most_common(2)
    if not ranking:
        return None
    top, count = ranking[0]
    if count < CATEGORY_SHARE * len(results) or (len(ranking) > 1 and ranking[1][1] == count):
        return None
    # Una segunda categoría de los mismos productos no es otro tipo; una de los demás, sí.
    rivals = Counter(c for r in results if top not in r.categories for c in r.categories)
    return top if max(rivals.values(), default=0) <= RIVAL_SHARE * count else None


def infer_type(topic: str, results: list[AmazonCandidate]) -> ProductType | None:
    """`results`: lo que devuelve Amazon al buscar el tema del artículo."""
    if len(results) < MIN_RESULTS:
        return None
    category = _dominant_category(results)
    titles = [_stems(r.title) for r in results]
    words = frozenset(w for w in _stems(topic) if sum(w in t for t in titles) >= WORD_SHARE * len(titles))
    return ProductType(category, words) if category and words else None
