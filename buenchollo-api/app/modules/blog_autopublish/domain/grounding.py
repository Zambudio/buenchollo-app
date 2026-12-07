"""Comprobación determinista de lo que la IA escribe sobre un producto
sustituto (lógica pura).

El publicador funciona sin revisión humana, así que después de la segunda
pasada de la IA (que compara cada afirmación con la ficha de Amazon) se quitan
las frases que siguen sin respaldo comprobable:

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


def grounded_text(text: str, sources: list[str]) -> str:
    """El texto sin las frases que no pasan la comprobación."""
    sentences = _SENTENCE_END.split(text.strip())
    return " ".join(s for s in sentences if s and is_grounded(s, sources)).strip()


def ground_section(data: dict, sources: list[str]) -> dict | None:
    """La sección con solo los datos comprobados; `None` si se queda sin
    análisis o sin ventajas."""
    paragraphs = [p for p in (grounded_text(t, sources) for t in data.get("paragraphs", [])) if p]
    pros = [t for t in data.get("pros", []) if is_grounded(t, sources)]
    cons = [t for t in data.get("cons", []) if is_grounded(t, sources)]
    if not paragraphs or not pros:
        return None
    return {**data, "paragraphs": paragraphs, "pros": pros, "cons": cons}
