"""Textos, categoría y hashtags de un chollo automático.

La IA redacta y aquí se comprueba: nada de precios, porcentajes, llamadas a la
acción ni cifras que no estén en la ficha de Amazon. Si insiste, no se publica."""

import asyncio
import logging
import re
import unicodedata
from collections.abc import Sequence
from types import SimpleNamespace
from typing import Any, Protocol

from app.modules.ai.domain.entities import COPY_FALLBACK_KEY
from app.modules.deal_autopilot.domain.rules import Offer
from app.modules.deal_autopilot.domain.targets import Target
from app.modules.deal_autopilot.infrastructure.repository import CategoryNode

logger = logging.getLogger(__name__)

TRIES = 2
MIN_TEXT, MAX_TELEGRAM, MAX_SHORT = 20, 450, 160
MAX_SOURCE = 3000

_FORBIDDEN = re.compile(
    r"€|\$|\beuros?\b|\bprecio|\bdescuento|\brebaj|\bofert|\bchollo|\bahorr|\bganga|\bhazte con|\bno te lo pierdas|"
    r"\baprovecha|\bse agote|\bcompra(?:lo|la)?\b|\bconsigue|\bconsiguelo|\bcorre a por|\bultimas unidades|https?://|www\.|#",
)
_MARKUP = re.compile(r"[*_`]{1,3}")
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")


class AIUnavailable(Exception):
    """La IA no responde: es una avería, no un problema del producto."""


class Enricher(Protocol):
    def enrich_product(self, product: Any, categories_prompt: str, provider: str | None = None) -> dict[str, Any]: ...


class Tagger(Protocol):
    async def suggest_categories(self, title: str, description: str, available: list[str]) -> list[str]: ...


def _plain(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(c))


def _numbers(text: str) -> set[str]:
    found = set()
    for raw in _NUMBER.findall(text):
        found.add(raw.replace(",", "."))
        found.add(re.sub(r"[.,]", "", raw))
    return found


def text_problem(text: str, source: str) -> str | None:
    """Por qué no se puede publicar ese texto, o None."""
    match = _FORBIDDEN.search(_plain(text))
    if match:
        return f"dice «{match.group(0)}»"
    known = _numbers(source)
    for raw in _NUMBER.findall(text):
        if raw.replace(",", ".") not in known and re.sub(r"[.,]", "", raw) not in known:
            return f"da la cifra {raw}, que no está en la ficha"
    return None


def clean_line(text: Any) -> str:
    return re.sub(r"\s+", " ", _MARKUP.sub("", str(text or ""))).strip()


def categories_for_prompt(nodes: Sequence[CategoryNode]) -> str:
    children: dict[str, list[CategoryNode]] = {}
    for node in nodes:
        if node.parent_id:
            children.setdefault(node.parent_id, []).append(node)
    lines = []
    for root in (n for n in nodes if not n.parent_id):
        lines.append(f"{root.id} | {root.name}")
        lines += [f"  {child.id} | {child.name}" for child in children.get(root.id, [])]
    return "\n".join(lines)


def pick_category(data: dict, nodes: Sequence[CategoryNode], target: Target) -> tuple[str, str | None]:
    """La que diga la IA si existe y es coherente; si no, la de la búsqueda."""
    by_id = {node.id: node for node in nodes}
    own = next(node for node in nodes if node.slug == target.subcategory)
    fallback = (own.parent_id, own.id) if own.parent_id else (own.id, None)
    root, sub = by_id.get(str(data.get("category_id"))), by_id.get(str(data.get("subcategory_id")))
    if sub is not None and sub.parent_id and (root is None or sub.parent_id == root.id):
        return sub.parent_id, sub.id
    return fallback


class CopyWriter:
    def __init__(self, enricher: Enricher, tagger: Tagger, hashtags: Sequence[str]):
        self.enricher = enricher
        self.tagger = tagger
        self.hashtags = list(hashtags)

    async def write(
        self, offer: Offer, title: str, target: Target | None, nodes: Sequence[CategoryNode]
    ) -> dict | None:
        """Textos listos para publicar, o None si no han salido bien. Sin `target` (un
        chollo que vuelve) no se elige categoría: ya tiene la suya.
        Lanza `AIUnavailable` si la IA no responde."""
        source = f"{offer.raw_title}\n" + "\n".join(offer.features)
        product = SimpleNamespace(title=offer.raw_title, description=source[:MAX_SOURCE])
        nodes = [n for n in nodes if _plain(n.name) != "varios" or (target and n.slug == target.subcategory)]
        prompt = categories_for_prompt(nodes)
        for attempt in range(TRIES):
            data = await asyncio.to_thread(self.enricher.enrich_product, product, prompt, "openai")
            if data.get(COPY_FALLBACK_KEY):
                raise AIUnavailable("la IA no ha devuelto textos")
            copy = self._checked(data, source, offer.asin)
            if copy is None:
                continue
            category_id, subcategory_id = pick_category(data, nodes, target) if target else (None, None)
            tags = await self.tagger.suggest_categories(offer.raw_title, copy["short"], self.hashtags)
            return {**copy, "title": title, "category_id": category_id, "subcategory_id": subcategory_id,
                    "tags": tags[:2]}
        return None

    @staticmethod
    def _checked(data: dict, source: str, asin: str) -> dict | None:
        telegram, short = clean_line(data.get("telegram_text")), clean_line(data.get("short_description"))
        problem = text_problem(f"{telegram}\n{short}", source)
        if problem is None and not MIN_TEXT <= len(telegram) <= MAX_TELEGRAM:
            problem = f"mide {len(telegram)} caracteres"
        if problem is None and not 5 <= len(short) <= MAX_SHORT:
            problem = "no trae un resumen corto válido"
        # De la ficha larga se quitan las líneas dudosas y se queda el resto.
        lines = str(data.get("long_description") or "").strip().splitlines()
        lines = [line for line in lines if text_problem(line, source) is None]
        long_text = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
        if problem is None and len(long_text) < 80:
            problem = "la descripción larga no se sostiene con la ficha"
        if problem is not None:
            logger.info("Textos de la IA rechazados para %s: %s", asin, problem)
            return None
        return {"telegram": telegram, "short": short, "long": long_text}
