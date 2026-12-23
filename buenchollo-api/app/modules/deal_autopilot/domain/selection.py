"""Qué chollo va después: calidad con variedad."""

from collections import Counter
from collections.abc import Sequence
from typing import Protocol, TypeVar

from app.modules.deal_autopilot.domain.similar import Kind

MEMORY = 8
MAX_SAME_FAMILY = 3
# Puntos que pierde un candidato por cada publicación reciente de su categoría.
REPEAT_PENALTY = 6.0


class Shown(Protocol):
    """Algo que ya ha salido o que va a salir."""

    family: str | None
    kind: Kind


class Selectable(Shown, Protocol):
    score: float


T = TypeVar("T", bound=Selectable)


def neighbours(recent: Sequence[Shown], following: Shown | None) -> list[Shown]:
    """Lo que sale justo antes y justo después."""
    return [*recent[:1], *([following] if following else [])]


def repeats_type(kind: Kind, near: Sequence[Shown]) -> int:
    """Con cuántos de los de al lado comparte tipo de producto, sea cual sea la marca."""
    return sum(bool(kind.types & shown.kind.types) for shown in near)


def rank(candidates: Sequence[T], recent: Sequence[Shown], following: Shown | None = None) -> list[T]:
    """Candidatos en orden de preferencia. `recent`: las últimas publicaciones, la más
    reciente primero. `following`: la manual que saldrá justo después, si se sabe.

    Mientras haya alternativa, no van seguidos dos del mismo tipo, de la misma
    familia ni de la misma marca, ni más de 3 de una familia entre los últimos 8."""
    recent = list(recent)[:MEMORY]
    near = neighbours(recent, following)
    last_brand = (recent[0].kind.brand or "").lower() if recent else ""
    per_family = Counter(shown.family for shown in recent)

    def order(item: T) -> tuple:
        brand = (item.kind.brand or "").lower()
        return (
            repeats_type(item.kind, near),
            sum(item.family == shown.family for shown in near),
            bool(brand) and brand == last_brand,
            per_family[item.family] >= MAX_SAME_FAMILY,
            -(item.score - REPEAT_PENALTY * per_family[item.family]),
        )

    return sorted(candidates, key=order)
