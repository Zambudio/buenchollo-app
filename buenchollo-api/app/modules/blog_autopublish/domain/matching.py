"""Filtros deterministas para emparejar un modelo del artículo con Amazon y con
las categorías del blog (lógica pura). La IA solo decide entre lo que pasa estos
filtros: nunca se acepta un producto cuyo título no nombre la marca y el modelo.
"""

from __future__ import annotations

import re

from app.modules.blog_autopublish.domain.article import normalize_key


def _tokens(text: str) -> list[str]:
    return [t for t in re.split(r"[^a-z0-9]+", normalize_key(text)) if t]


def _token_set(text: str) -> set[str]:
    tokens = _tokens(text)
    # «P-4» y «P4», «X410-SL» y «X410SL»: también cuentan las parejas pegadas.
    return set(tokens) | {a + b for a, b in zip(tokens, tokens[1:])}


# «compatible con …» hasta el siguiente separador del título.
_COMPATIBLE = re.compile(r"\bcompatib.*?(?=[|;,(]| [-–—] |$)", re.I)
# Desde aquí un modelo puede ser el de otro producto: «Funda para ratón Razer…».
_FOR_OTHER = re.compile(r"\b(?:compatib|para\b|for\b).*", re.I | re.S)


def title_names_model(name: str, title: str) -> bool:
    """El título de Amazon nombra la marca (primera palabra) y todos los
    códigos de modelo (palabras con cifras) del nombre del artículo.

    Lo que va en «compatible con …» o detrás de «para <marca>» es de otro
    producto: una fuente «compatible con WORX M700» no es el robot."""
    wanted = _tokens(name)
    if not wanted:
        return False
    own = _COMPATIBLE.sub("", title)
    available = _token_set(own)
    brand = wanted[0]
    tokens = _tokens(own)
    position = tokens.index(brand) if brand in tokens else 0
    if position and tokens[position - 1] in ("para", "for"):
        return False
    codes = [t for t in wanted[1:] if any(c.isdigit() for c in t)]
    words = [t for t in wanted[1:] if t not in codes and len(t) > 2]
    if brand not in available or not all(code in available for code in codes):
        return False
    # «Pro», «Max», «Mini»… en el nombre son parte del modelo: «Crucial X9» no es el X9 Pro.
    if not all(word in available for word in wanted[1:] if word in _VARIANT_WORDS):
        return False
    # Sin código de modelo, el nombre debe aparecer casi entero (p. ej. «Echo Show»).
    if not codes:
        return all(word in available for word in words)
    return True


_BUNDLE = re.compile(r"\+\s*(?:pack|kit|lote|\d)|\bpack de\b|\blote de\b|\bkit de\b|\brecambio", re.I)


def is_bundle_or_accessory(title: str) -> bool:
    """Packs con accesorios, kits y recambios (no mira «compatible con»)."""
    return bool(_BUNDLE.search(title))


_ACCESSORY_WORDS = {"funda", "fundas", "estuche", "carcasa", "correa", "protector", "cuchilla", "cuchillas",
                    "almohadillas", "bolsa", "bolsas", "repuesto", "repuestos", "accesorio", "accesorios"}


def _names_accessory(name: str, title: str) -> bool:
    """El título trae una palabra de accesorio que el nombre buscado no tiene."""
    return bool(_ACCESSORY_WORDS & (set(_tokens(title)) - set(_tokens(name))))


def name_coverage(name: str, title: str) -> float:
    """Fracción de palabras del nombre (sin la marca) que aparecen en el título."""
    wanted = _tokens(name)[1:]
    if not wanted:
        return 1.0
    available = _token_set(title)
    return sum(token in available for token in wanted) / len(wanted)


def best_candidates(name: str, titles: list[str]) -> list[int]:
    """Índices que nombran el modelo, sin packs ni accesorios, y con la mayor
    cobertura del nombre (descarta «IQ Slim» cuando hay «IQ Home Office»)."""
    passing = [i for i, t in enumerate(titles) if title_names_model(name, t) and not is_bundle_or_accessory(t)]
    words = [t for t in _tokens(name)[1:] if not any(c.isdigit() for c in t)]
    # Con una sola palabra de serie («Powershred») manda el código de modelo:
    # muchos anuncios no la repiten. Con varias («IQ Home Office») forman parte
    # del modelo y descartan a sus hermanos («IQ Slim»).
    if len(passing) < 2 or len(words) < 2:
        return passing
    best = max(name_coverage(name, titles[i]) for i in passing)
    return [i for i in passing if name_coverage(name, titles[i]) == best]


_VARIANT_WORDS = {"s", "sl", "slim", "mini", "pro", "plus", "max", "xl", "lite", "ultra", "se", "air", "active"}


# «G3», «V2», «Gen4», «MK2»: la generación. Más largo suele ser una referencia interna.
_GENERATION = re.compile(r"[a-z]{1,2}\d|[a-z]\d{2}|gen\d")
_MEASURE = re.compile(r"\d+(?:gb|tb|mah|wh?|v|hz|mm|cm|m|ml|l|kg|g|pack|uds?)")


def complete_model(name: str, model: str, title: str) -> str:
    """El nombre con lo que distingue al modelo de Amazon y le falta: «HP OMEN 27q» con
    modelo «OMEN 27q G3» es otro monitor. Solo añade la generación («G3», «V2») y la variante
    («Pro») y, si el nombre no tiene ningún código, el que también salga en el título. Lo demás
    son referencias internas («HX9992/12», «6281») que no dicen nada al lector."""
    words = name.split()
    brand = _tokens(name)[:1]
    in_title = _token_set(title)
    has_code = any(c.isdigit() for c in name)

    def has(tokens: set[str], word: str) -> bool:
        parts = _tokens(word)
        return "".join(parts) in tokens or all(part in tokens for part in parts)

    model_words = [w for w in (raw.strip("(),;|") for raw in model.split()) if _tokens(w) and _tokens(w) != brand]
    if not any(has(in_title, word) for word in model_words):
        return name
    position = len(words)
    for word in model_words:
        code = "".join(_tokens(word))
        at = next((i for i, own in enumerate(words) if "".join(_tokens(own)) == code), None)
        if at is not None:
            position = at + 1
            continue
        if has(_token_set(" ".join(words)), word) or _MEASURE.fullmatch(code):
            continue
        tells = any(c.isdigit() for c in code) and (not code.isdigit() or len(code) == 1)
        only_code = tells and not has_code and has(in_title, word)
        if code in _VARIANT_WORDS or _GENERATION.fullmatch(code) or only_code:
            words.insert(position, word)
            position += 1
    return " ".join(words)


def names_only_known_codes(name: str, model: str, title: str) -> bool:
    """Los códigos con cifras del nombre están en el título o el modelo de Amazon."""
    known = _token_set(title) | _token_set(model)
    return all(token in known for token in _tokens(name) if any(c.isdigit() for c in token))


def _other_model(token: str, codes: list[str]) -> bool:
    """Lo que sigue al nombre lo convierte en otro modelo: una variante («Slim»)
    o, si el nombre no tiene código, un número («MX Brio 705»)."""
    return token in _VARIANT_WORDS or (not codes and any(c.isdigit() for c in token))


def exact_name_match(name: str, titles: list[str]) -> int | None:
    """Primer título que identifica el modelo sin ambigüedad: empieza por la
    marca y el código de modelo («Fellowes LX85 - …», sin «Slim», «Pro»…) o,
    en nombres con dos o más palabras de serie («Leitz IQ Home Office P4»),
    contiene la marca y el modelo completo seguido. Si van detrás de «para» o
    «compatible con», o el título nombra un accesorio («Funda protectora Razer…»),
    no es exacto: decide la IA."""
    wanted = _tokens(name)
    if not wanted:
        return None
    series = [t for t in wanted[1:] if not any(c.isdigit() for c in t)]
    model = wanted[1:]
    size = len(model)
    codes = [t for t in model if any(c.isdigit() for c in t)]
    for index, title in enumerate(titles):
        tokens = _tokens(title)
        # «Fellowes LX85 - Trituradora…»: el título empieza por marca y modelo.
        head = [wanted[0], *codes]
        if (
            codes
            and tokens[: len(head)] == head
            and (len(tokens) == len(head) or tokens[len(head)] not in _VARIANT_WORDS)
            and not is_bundle_or_accessory(title)
            and not _names_accessory(name, title)
        ):
            return index
    if len(series) < 2:
        return None
    for index, title in enumerate(titles):
        tokens = _tokens(_FOR_OTHER.sub("", title))
        if wanted[0] in tokens and not is_bundle_or_accessory(title) and not _names_accessory(name, title) and any(
            tokens[i:i + size] == model and (i + size == len(tokens) or not _other_model(tokens[i + size], codes))
            for i in range(len(tokens) - size + 1)
        ):
            return index
    return None


_TOPIC_PREFIX = re.compile(r"^(?:los |las )?(?:mejores|mejor)\s+", re.I)
_TOPIC_SUFFIX = re.compile(r"\s+(?:de|en|para)\s+20\d\d\b.*$|\s+20\d\d\b.*$", re.I)


def article_topic(title: str) -> str:
    """«Mejores destructoras de papel de 2026» → «destructoras de papel»: se
    añade a la búsqueda cuando el nombre solo no da resultados del producto."""
    topic = _TOPIC_PREFIX.sub("", title.strip())
    topic = _TOPIC_SUFFIX.sub("", topic)
    return topic.split(":")[0].strip()


def match_category(wanted: str | None, names: list[str]) -> int | None:
    """Índice de la categoría con el mismo nombre (sin tildes ni mayúsculas)."""
    if not wanted:
        return None
    key = normalize_key(wanted)
    for index, name in enumerate(names):
        if normalize_key(name) == key:
            return index
    return None
