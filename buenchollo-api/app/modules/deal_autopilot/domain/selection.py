"""Qué chollo va después: calidad con variedad."""

from collections import Counter
from collections.abc import Sequence
from typing import Protocol, TypeVar

MEMORY = 8
MAX_SAME_FAMILY = 3
# Puntos que pierde un candidato por cada publicación reciente de su categoría.
REPEAT_PENALTY = 6.0


class Selectable(Protocol):
    family: str
    brand: str | None
    score: float


T = TypeVar("T", bound=Selectable)


def rank(candidates: Sequence[T], recent: Sequence[tuple[str | None, str | None]]) -> list[T]:
    """Candidatos en orden de preferencia. `recent`: (familia, marca) de las
    últimas publicaciones, la más reciente primero.

    No van seguidos dos de la misma familia ni de la misma marca, ni más de 3 de
    una familia entre los últimos 8, mientras haya alternativa."""
    recent = list(recent)[:MEMORY]
    last_family, last_brand = recent[0] if recent else (None, None)
    per_family = Counter(family for family, _ in recent)

    def order(item: T) -> tuple:
        brand = (item.brand or "").lower()
        return (
            item.family == last_family,
            bool(brand) and brand == (last_brand or "").lower(),
            per_family[item.family] >= MAX_SAME_FAMILY,
            -(item.score - REPEAT_PENALTY * per_family[item.family]),
        )

    return sorted(candidates, key=order)
