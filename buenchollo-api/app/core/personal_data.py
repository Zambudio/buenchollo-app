"""¿Un texto libre puede llevar un correo, un teléfono o una dirección web?"""

import html
import re
import unicodedata
from urllib.parse import unquote

# Correos (también escritos sin @) y direcciones web.
_CONTACT = re.compile(
    r"@|arroba|[(\[]at[)\]]|https?:|\bwww\.|gmail|hotmail"
    r"|\b(?:icloud|live|outlook|proton|protonmail|yahoo)[\W_]+(?:com|es|me|net)\b"
    r"|[a-z0-9]\.(?:cat|com|es|eu|info|io|net|org)\b",
    re.IGNORECASE,
)
# Teléfono, DNI o tarjeta, sin contar lo que separe las cifras.
_LONG_NUMBER = re.compile(r"\d{7,}")


def decode(raw: str) -> str:
    """Deshace los disfraces habituales al pegar: %40, &#64;, letras anchas y caracteres invisibles."""
    text = html.unescape(unquote(unquote(raw)))
    return "".join(char for char in unicodedata.normalize("NFKC", text) if unicodedata.category(char) != "Cf")


def looks_personal(decoded: str) -> bool:
    return bool(_CONTACT.search(decoded) or _LONG_NUMBER.search(re.sub(r"[\W_]+", "", decoded)))
