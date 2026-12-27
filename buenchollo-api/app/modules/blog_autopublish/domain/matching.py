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


# «G3», «X24», «MK2»: la generación. Más largo suele ser una referencia interna.
_GENERATION = re.compile(r"[a-z]{1,2}\d|[a-z]\d{2}|gen\d{1,2}")
_GENERATION_WORDS = {"gen", "generacion", "generation"}
_ORDINAL = re.compile(r"(\d{1,2})(?:a|o|st|nd|rd|th)?")
# «V1», «V3.2»: suele ser la revisión del aparato. Solo cuenta si el título también la dice.
_REVISION = re.compile(r"v\d+")
_REGION = re.compile(r"\((?:eu|uk|us|es|de|fr|it|int|global)\)", re.I)
_UNIT = (
    r"(?:[mgt]b|[mg]bps|m?ah|ma|amp|k?wh?|vatios?|v|voltios?|[kmg]?hz|mm|cm|km|metros?|ml|cl|l|litros?|k?g|kilos?|gramos?"
    r"|in|inch(?:es)?|pulgadas?|h|horas?|min|minutos?|ms|fps|dpi|lm|lumens?|lumenes|db|mp|pa|bar|rpm"
    r"|pack|uds?|unidad(?:es)?|piezas?|pcs)"
)
_MEASURE = re.compile(rf"\d+{_UNIT}")
# Solo con espacio («16 A», «5 m»): pegadas son modelos («Pixel 8a», «Adventurer 5M»).
_SPACED_UNITS = {"a": "amp", "m": "metros"}
_UNIT_SIGNS = ('"', "″", "”", "''", "%", "°")
_MAX_RUN = 5
# «G2», «Pro», «2» o «(2.ª generación)» detrás del nombre; «(27 pulgadas)» y «2,5 kg» no lo son.
_OTHER_VERSION = (
    r"[\s(\-]+(?:(?:[a-z]{1,2}\d|gen|pro|plus|max|ultra|lite|mini|slim)\b"
    r"|(?:de\s+)?\d{1,2}(?:\.?[ªº]|a)(?!\w)"
    rf"|\d{{1,2}}(?!\w|[.,]\d|\s*(?:{_UNIT}\b|m\b|[\"″”%°]|'')))"
)
# «Insta360», «8BitDo»: las cifras de la marca no son un código de modelo.
_BRAND_WITH_DIGITS = re.compile(r"\d*[a-z]{4,}\d*")

_Unit = tuple[str, list[str]]  # texto tal cual y sus palabras normalizadas


def _units(text: str) -> list[_Unit]:
    """Las palabras del texto, con «Gen 2», «2.ª generación» o «MK 2» como una sola."""
    words = [(word, _tokens(word)) for word in text.split()]
    words = [(word, tokens) for word, tokens in words if tokens]
    units: list[_Unit] = []
    index = 0
    while index < len(words):
        word, tokens = words[index]
        code = "".join(tokens)
        following = "".join(words[index + 1][1]) if index + 1 < len(words) else ""
        glued = re.fullmatch(r"gen(\d{1,2})", code)
        ordinal = _ORDINAL.fullmatch(code)
        pair = None
        if code in _GENERATION_WORDS and re.fullmatch(r"\d{1,2}", following):
            pair = f"gen{following}"
        elif ordinal and following in _GENERATION_WORDS:
            pair = f"gen{ordinal[1]}"
        elif code == "mk" and re.fullmatch(r"\d", following):
            pair = f"mk{following}"
        if pair:
            units.append((f"{word} {words[index + 1][0]}", [pair]))
            index += 2
            continue
        units.append((word, [code] if glued else tokens))
        index += 1
    return units


def _join_measures(units: list[_Unit]) -> list[_Unit]:
    """«1 TB», «45 W» y «27"» como una sola palabra: son medidas, no un número de modelo."""
    joined: list[_Unit] = []
    for text, tokens in units:
        before = "".join(joined[-1][1]) if joined else ""
        unit = _SPACED_UNITS.get("".join(tokens), "".join(tokens))
        if before.isdigit() and _MEASURE.fullmatch(before + unit):
            joined[-1] = (f"{joined[-1][0]} {text}", [before + unit])
        elif "".join(tokens).isdigit() and text.rstrip("(),;|").endswith(_UNIT_SIGNS):
            joined.append((text, ["".join(tokens) + "pulgadas"]))
        else:
            joined.append((text, tokens))
    return joined


def _runs(units: list[_Unit]) -> dict[str, int]:
    """Cada secuencia de palabras seguidas, pegada, y en qué unidad acaba: así da igual
    «WH-1000XM5», «WH 1000XM5» o «WH1000XM5»."""
    flat = [(token, owner) for owner, (_, tokens) in enumerate(units) for token in tokens]
    runs: dict[str, int] = {}
    for start in range(len(flat)):
        joined = ""
        for token, owner in flat[start:start + _MAX_RUN]:
            joined += token
            runs.setdefault(joined, owner)
    for token, owner in flat:  # «Beam 2» y «Beam Gen 2» dicen la misma generación
        if token.isdigit():
            runs.setdefault(f"gen{token}", owner)
        elif re.fullmatch(r"gen\d+", token):
            runs.setdefault(token[3:], owner)
    return runs


def _found(units: list[_Unit], other: list[_Unit]) -> list[int | None]:
    """Para cada unidad, tras cuál de `other` está dicha (`None`: no está)."""
    runs = _runs(other)
    flat = [(token, owner) for owner, (_, tokens) in enumerate(units) for token in tokens]
    where: list[int | None] = [None] * len(flat)
    for start in range(len(flat)):
        for stop in range(start + 1, min(len(flat), start + _MAX_RUN) + 1):
            end = runs.get("".join(token for token, _ in flat[start:stop]))
            if end is not None:
                for index in range(start, stop):
                    where[index] = end if where[index] is None else where[index]
    result: list[int | None] = []
    for owner in range(len(units)):
        ends = [end for end, (_, own) in zip(where, flat) if own == owner]
        result.append(None if None in ends else max(ends))
    return result


def complete_model(name: str, model: str, title: str) -> str:
    """El nombre con lo que distingue al modelo de Amazon y le falta: «HP OMEN 27q» con
    modelo «OMEN 27q G3» es otro monitor. Solo añade la generación («G3», «Gen 2») y la
    variante («Pro») y, si el nombre no tiene ningún código, el que también salga en el título.
    Una cifra suelta va siempre con su palabra («SUPERLIGHT 2»). Lo demás son revisiones,
    regiones y referencias internas («V1», «(EU)», «HX9992/12») que no dicen nada al lector."""
    own = _units(name)
    brand = _tokens(name)[:1]
    parts = [unit for unit in _join_measures(_units(_REGION.sub(" ", model))) if unit[1] != brand]
    title_units = _join_measures(_units(title))
    in_title = _found(parts, title_units)
    if not any(end is not None and len("".join(tokens)) > 1 for end, (_, tokens) in zip(in_title, parts)):
        return name
    title_runs = _runs(title_units)
    own_words = _tokens(name)
    if own_words and _BRAND_WITH_DIGITS.fullmatch(own_words[0]):
        own_words = own_words[1:]
    has_code = any(c.isdigit() for word in own_words for c in word)
    in_name = _found(parts, own)
    position = len(own)
    added: list[tuple[int, str]] = []
    previous = None  # texto de la palabra anterior del modelo si falta en el nombre
    for index, (text, tokens) in enumerate(parts):
        text, code = text.strip("(),;|"), "".join(tokens)
        missing, previous = previous, None
        if in_name[index] is not None:
            position = in_name[index] + 1
            continue
        said = in_title[index] is not None
        if code.isdigit():
            pair = "".join(parts[index - 1][1]) + code if index else ""
            if has_code or len(code) > 2 or pair not in title_runs:
                continue
            text = f"{missing} {text}" if missing else text
        elif _MEASURE.fullmatch(code) or (_REVISION.fullmatch(code) and not said):
            continue
        elif not (
            code in _VARIANT_WORDS
            or _GENERATION.fullmatch(code)
            or (any(c.isdigit() for c in code) and not has_code and said)
        ):
            previous = text
            continue
        added.append((position, text))
    words = [text for text, _ in own]
    for place, text in reversed(added):
        words.insert(place, text)
    return " ".join(words) if added else name


def names_only_known_codes(name: str, model: str, title: str) -> bool:
    """Los códigos con cifras del nombre están en el título o el modelo de Amazon."""
    units = _units(name)
    places = zip(units, _found(units, _units(title)), _found(units, _units(model)))
    return all(
        in_title is not None or in_model is not None
        for (_, tokens), in_title, in_model in places
        if any(c.isdigit() for token in tokens for c in token)
    )


def use_full_name(text: str, written: str, name: str, others: list[str]) -> str:
    """El texto con `name` donde la IA escribió el nombre corto. La mención sin marca («el
    OMEN 27q») solo se completa si lleva un código y ningún otro producto lo comparte."""
    if not written or written == name:
        return text
    text = _replace_name(text, written, name, others)
    short, long = (value.split(maxsplit=1)[1:] for value in (written, name))
    if not short or not long or written.split()[0] != name.split()[0]:
        return text
    has_code = len(short[0].split()) > 1 and any(c.isdigit() for c in short[0])
    if not has_code or not set(written.split()) <= set(name.split()):
        return text
    if any("".join(_tokens(short[0])) in "".join(_tokens(other)) for other in others):
        return text
    return _replace_name(text, short[0], long[0], [])


def _replace_name(text: str, short: str, name: str, others: list[str]) -> str:
    """Cambia `short` por `name`, con límites de palabra y sin tocar lo que ya está completo, el
    nombre de otro producto ni otra generación o variante («HP OMEN 27q G2», «Crucial X9 Plus»)."""
    keep = "|".join(r"[\s(\-]*".join(re.escape(word) for word in full.split()) for full in [*others, name])
    pattern = re.compile(rf"(?<!\w)(?:({keep})|{re.escape(short)}(?!{_OTHER_VERSION}))(?!\w|-\w)", re.I)
    return pattern.sub(lambda match: match[0] if match[1] else name, text)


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
