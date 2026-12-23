"""Regla de texto del buscador de chollos (ADR-030).

Convierte una consulta en expresiones regulares (sintaxis común a Python y
PostgreSQL) que un título normalizado debe cumplir todas, en cualquier orden, y
propone correcciones de erratas. Los números y modelos nunca se aproximan.
"""

import re

from app.core.text import normalize

MAX_QUERY_LENGTH = 100
MAX_TERMS = 12
MAX_CORRECTIONS = 10
# Comparar con el vocabulario ocupa la CPU del proceso: más palabras desconocidas no se corrigen.
MAX_UNKNOWN_WORDS = 3

_STOPWORDS = frozenset("a al con de del el en la las los o para pulgadas por un una y".split())
# Distinguen un modelo de otro: solo como palabra completa («pro» no es «procesador»).
VARIANTS = frozenset("air fe lite max mini plus pro se super ti ultra xl".split())
_UNITS = frozenset("cm g gb hz k kg mah mb mm mp tb w".split())
_NOT_CAPACITY = r"(?! ?(?:gb|tb|mb|g)(?![a-z0-9]))"
_MEASURE = r"(?=$|[^a-z]|(?:w|hz|mm|cm|kg|mp|mah)(?![a-z]))"


def _tokens(query: str) -> list[str]:
    """Palabras de la consulta, con cada cifra unida a su unidad («8 gb» → «8gb»)."""
    if len(query) > MAX_QUERY_LENGTH:
        # Por el último espacio, para no partir un modelo.
        head = query[: MAX_QUERY_LENGTH + 1]
        query = head.rsplit(maxsplit=1)[0] if any(map(str.isspace, head)) else head
    tokens: list[str] = []
    for word in normalize(query).split():
        if tokens and word in _UNITS and _is_number(tokens[-1]):
            tokens[-1] += word
        else:
            tokens.append(word)
    return tokens[:MAX_TERMS]


def _is_number(token: str) -> bool:
    return token.replace(".", "").isdigit()


def _right_guard(token: str) -> str:
    """Un número no puede continuar (S24 ≠ S240, 10 ≠ 10.9) ni ser una capacidad (16 ≠ 16 GB)."""
    digits = re.search(r"[0-9.]+$", token)
    if not digits:
        return r"(?![a-z])"
    return r"(?!\.?[0-9])" + (_NOT_CAPACITY if len(digits.group()) <= 2 else "")


def _compact(token: str) -> str:
    """Letras y cifras del mismo modelo, con o sin espacio: «iphone15» = «iphone 15»."""
    runs = re.findall(r"[a-z]+|[0-9.]+", token)
    pattern = re.escape(runs[0])
    for previous, current in zip(runs, runs[1:]):
        letters = current if current.isalpha() else previous
        separable = len(letters) > 1 or current in _UNITS
        pattern += (" ?" if separable else "") + re.escape(current)
    return pattern


def _left_guard(token: str) -> str:
    if token[0].isdigit():
        return r"(?<![0-9])(?<![0-9]\.)"
    single_letter = len(token) == 1 or not token[1].isalpha()
    return r"(?<![a-z0-9])" if single_letter else r"(?<![a-z])"


def _joined(left: str, right: str) -> str:
    guard = "" if (left + right).isalpha() and len(left + right) > 3 else _left_guard(left)
    end = "" if right.isalpha() and len(right) > 1 else _right_guard(right)
    return f"{guard}{_compact(left)} ?{_compact(right)}{end}"


def _pattern(tokens: list[str], index: int) -> str:
    token = tokens[index]
    previous = tokens[index - 1] if index else None
    following = tokens[index + 1] if index + 1 < len(tokens) else None

    if _is_number(token):
        end = _right_guard(token)
        if len(token) <= 2:
            end += _MEASURE
        # «5070» también es «RTX5070»; con 1-2 cifras no: el «17» de «A17» es otra cosa.
        start = r"(?<![a-z0-9])(?<![0-9]\.)" if len(token) <= 2 else _left_guard(token)
        options = [f"{start}{re.escape(token)}{end}"]
        if previous and previous[-1].isalpha():
            options.append(f"{_joined(previous, token)}{_MEASURE if len(token) <= 2 else ''}")
        return "|".join(options)

    if not token.isalpha():
        return f"{_left_guard(token)}{_compact(token)}{_right_guard(token)}"

    if token in VARIANTS or len(token) == 1:
        options = [f"{_left_guard(token)}{token}{_right_guard(token)}"]
        if previous:
            options.append(_joined(previous, token) + r"(?![a-z])")
        if following:
            options.append(_joined(token, following))
        return "|".join(options)

    return f"(?<![a-z]){token}" if len(token) == 2 else token


def term_patterns(query: str, corrections: dict[str, list[str]] | None = None) -> list[str]:
    """Una expresión por palabra; el título normalizado debe cumplirlas todas."""
    return [pattern for _, pattern in terms(query, corrections)]


def terms(query: str, corrections: dict[str, list[str]] | None = None) -> list[tuple[str, str]]:
    """Cada palabra que cuenta de la consulta, con su expresión."""
    tokens = _tokens(query)
    indexes = [i for i, token in enumerate(tokens) if token not in _STOPWORDS] or range(len(tokens))
    result = []
    for i in indexes:
        pattern = _pattern(tokens, i)
        words = (corrections or {}).get(tokens[i])
        if words:
            pattern = f"{pattern}|(?<![a-z])(?:{'|'.join(words)})(?![a-z])"
        result.append((tokens[i], pattern))
    return result


def _tolerance(word: str) -> int:
    if len(word) < 5:
        return 0
    return 1 if len(word) < 8 else 2


def correctable_words(query: str) -> list[str]:
    return [
        token
        for token in dict.fromkeys(_tokens(query))
        if token.isalpha() and _tolerance(token) and token not in VARIANTS and token not in _STOPWORDS
    ]


def suggest_corrections(query: str, vocabulary: set[str]) -> dict[str, list[str]]:
    """Palabras del catálogo más parecidas a cada palabra que no existe en él."""
    unknown = [word for word in correctable_words(query) if word not in vocabulary]
    if len(unknown) > MAX_UNKNOWN_WORDS:
        return {}
    corrections = {}
    for word in unknown:
        limit = _tolerance(word)
        letters = set(word)
        by_distance: dict[int, list[str]] = {}
        for candidate in vocabulary:
            # Cada error cambia como mucho una letra distinta: descarta barato casi todo.
            if (
                abs(len(candidate) - len(word)) <= limit
                and len(letters.difference(candidate)) <= limit
                and candidate.isalpha()
            ):
                distance = _edit_distance(word, candidate, limit)
                if distance <= limit:
                    by_distance.setdefault(distance, []).append(candidate)
        if by_distance:
            corrections[word] = sorted(by_distance[min(by_distance)])[:MAX_CORRECTIONS]
    return corrections


def _edit_distance(a: str, b: str, limit: int) -> int:
    """Levenshtein contando como un solo error dos letras vecinas cambiadas de orden.
    Al pasar de `limit` deja de calcular."""
    before_last: list[int] = []
    last = list(range(len(b) + 1))
    for i, char_a in enumerate(a, 1):
        current = [i]
        for j, char_b in enumerate(b, 1):
            cost = min(last[j] + 1, current[j - 1] + 1, last[j - 1] + (char_a != char_b))
            if i > 1 and j > 1 and char_a == b[j - 2] and a[i - 2] == char_b:
                cost = min(cost, before_last[j - 2] + 1)
            current.append(cost)
        if min(current) > limit and min(last) > limit:
            return limit + 1
        before_last, last = last, current
    return last[-1]
