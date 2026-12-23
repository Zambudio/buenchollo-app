"""Normalización de texto para buscar y comparar: minúsculas, sin tildes ni signos."""

import re
import unicodedata

# Letras con signo y su equivalente. Las usa también el SQL del buscador, que debe
# normalizar los títulos igual que aquí la consulta.
_ACCENTED = "áàäâãåāéèëêēíìïîīóòöôõøōúùüûūñçýÿ"
_PLAIN = "aaaaaaaeeeeeiiiiiooooooouuuuuncyy"
ACCENTED = _ACCENTED + _ACCENTED.upper()
PLAIN = _PLAIN * 2

# Sustituciones en orden, con sintaxis común a Python y PostgreSQL.
NORMALIZE_STEPS = (
    (r"([0-9])\.([0-9]{3})(?![0-9])", r"\1\2"),  # 10.000 → 10000
    (r"([0-9]),([0-9])", r"\1.\2"),  # 10,9 → 10.9
    (r"([a-z0-9])\+(?![a-z0-9])", r"\1 plus "),  # S24+ → s24 plus
    (r"([^a-z0-9.]|\.(?![0-9])|(?<![0-9])\.)+", " "),
)

_TRANSLATION = str.maketrans(ACCENTED, PLAIN)


def normalize(text: str) -> str:
    result = unicodedata.normalize("NFC", text).translate(_TRANSLATION).lower()
    for pattern, replacement in NORMALIZE_STEPS:
        result = re.sub(pattern, replacement, result)
    return result.strip()


def normalized_sql(expression: str) -> str:
    """El mismo resultado que `normalize`, como expresión SQL inmutable."""
    sql = f"lower(translate(normalize({expression}, NFC), '{ACCENTED}', '{PLAIN}'))"
    for pattern, replacement in NORMALIZE_STEPS:
        sql = f"regexp_replace({sql}, '{pattern}', '{replacement}', 'g')"
    return f"btrim({sql})"
