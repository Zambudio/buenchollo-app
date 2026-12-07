"""Comprobación determinista de lo que la IA escribe sobre un producto
sustituto (lógica pura).

El publicador funciona sin revisión humana. La IA juzga cada afirmación contra
la ficha de Amazon (`section_claims` / `keep_supported`) y, además, se quitan
siempre las frases sin respaldo comprobable:

- las que dan una cifra que no aparece en la ficha («4 × 12 mm» cuando la
  ficha dice 4 × 40, «35 horas de batería», «USB-C 3.2», «1-3 usuarios»);
- las que hablan de la ficha en vez del producto («la ficha no indica…»,
  «no se especifica…»).
"""

from __future__ import annotations

import re
import unicodedata

_LISTING_TALK = re.compile(
    r"\bficha\b|\bno se (?:especifica|indica|detalla|menciona)|\bno (?:especifica|indica|detalla|menciona)\b",
    re.I,
)
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*(?:\s*[x×]\s*\d+(?:[.,]\d+)*)*")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


def _numbers(text: str) -> set[str]:
    """Cifras sin separadores («3.000» = «3,000» = «3000»; «4 × 12» = «4x12»)."""
    text = unicodedata.normalize("NFKC", text)
    return {re.sub(r"[.,\s]", "", m).replace("×", "x").lower() for m in _NUMBER.findall(text)}


def talks_about_listing(text: str) -> bool:
    return bool(_LISTING_TALK.search(text))


def unsupported_numbers(text: str, sources: list[str]) -> set[str]:
    return _numbers(text) - _numbers(" ".join(sources))


def is_grounded(text: str, sources: list[str]) -> bool:
    return not talks_about_listing(text) and not unsupported_numbers(text, sources)


def _sentences(text: str) -> list[str]:
    return [s for s in _SENTENCE_END.split(text.strip()) if s]


def grounded_text(text: str, sources: list[str]) -> str:
    """El texto sin las frases que no pasan la comprobación."""
    return " ".join(s for s in _sentences(text) if is_grounded(s, sources)).strip()


def section_claims(data: dict) -> list[str]:
    """Las afirmaciones de una sección, en orden: cada frase de los párrafos y
    cada ventaja y punto «a tener en cuenta»."""
    return [s for t in data.get("paragraphs", []) for s in _sentences(t)] + [
        *data.get("pros", []), *data.get("cons", []),
    ]


def keep_supported(data: dict, supported: list[bool]) -> dict:
    """La sección solo con las afirmaciones respaldadas (mismo orden que
    `section_claims`)."""
    verdicts = iter(supported)
    paragraphs = [" ".join(s for s in _sentences(t) if next(verdicts)) for t in data.get("paragraphs", [])]
    pros = [t for t in data.get("pros", []) if next(verdicts)]
    cons = [t for t in data.get("cons", []) if next(verdicts)]
    return {**data, "paragraphs": [p for p in paragraphs if p], "pros": pros, "cons": cons}


def ground_section(data: dict, sources: list[str]) -> dict | None:
    """La sección con solo los datos comprobados; `None` si se queda sin
    análisis o sin ventajas."""
    paragraphs = [p for p in (grounded_text(t, sources) for t in data.get("paragraphs", [])) if p]
    pros = [t for t in data.get("pros", []) if is_grounded(t, sources)]
    cons = [t for t in data.get("cons", []) if is_grounded(t, sources)]
    if not paragraphs or not pros:
        return None
    return {**data, "paragraphs": paragraphs, "pros": pros, "cons": cons}
