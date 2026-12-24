"""¿Cita un texto de la ficha un precio, un descuento o un cupón que ya no valen?
(ADR-033). Solo lo que cita se cambia: «relación calidad-precio» o «100 % algodón» no.

No es `may_quote_old_price`, que es muy amplia a propósito: allí el texto se rehace
delante del dueño; aquí se sustituiría en su web sin que lo vea."""

import math
import re
import unicodedata
from collections.abc import Iterable
from decimal import Decimal

_URL = re.compile(r"https?://\S+")
_AMOUNT = re.compile(r"\d\s*(?:€|euros?\b|eur\b)|(?:€|\beur)\s*\d")

_PERCENT = r"\d+(?:[.,]\d+)?\s*(?:%|por\s*ciento\b)"
# «Ahorra un 30 % de energía» no habla del precio; «en esta compra», sí.
_OF_ANOTHER = (
    r"(?!\s*energetic)(?!\s*(?:de|en|del)\s+(?!(?:(?:el|la|su|tu|esta?|este)\s+)?"
    r"(?:descuento|rebaja|precio|pvp|compra|pedido|oferta|amazon)\b))"
)
_FILLER = r"\W*(?:(?:de|del|el|un|hasta|casi|mas)\s+){0,4}"
_DISCOUNT = re.compile("|".join((
    rf"\b(?:descuentos?|dto|rebajas|rebajad[oa]s?){_FILLER}{_PERCENT}",
    rf"\brebaja\s+(?:del|de)\s+(?:(?:un|hasta|casi)\s+)*{_PERCENT}",
    rf"\b(?:rebaja|ahorr\w*){_FILLER}{_PERCENT}{_OF_ANOTHER}",
    rf"{_PERCENT}\s*(?:de\s+)?(?:descuento|dto\b|rebaja|mas\s+barat)",
    rf"{_PERCENT}\s*de\s+ahorro\b{_OF_ANOTHER}",
    rf"(?<!\w)(?<!\d\s)-{_PERCENT}{_OF_ANOTHER}",
)))
_COUPON = re.compile(r"\bcupon(?:es)?\b|\bcodigos?\s+(?:promo|(?:de\s+)?descuento)")
_CLAIM = re.compile(
    r"\bminimos?\s+historicos?|\bprecios?\s+minimos?|\bmitad\s+de(?:l|\s+su)?\s+precio|\bmejor(?:es)?\s+precios?\b"
    r"|\bnunca\b[^.\n]{0,40}\btan\s+barat|\bbarat[oa]s?\s+que\s+nunca|\bprecio\s+mas\s+bajo"
)

# Un precio sin símbolo: hasta tres palabras después de una de estas, en la misma frase.
_GAP = r"[^\w.;!?\n]+"
_LEADS = re.compile(
    rf"\b(?:queda\w*|baja\w*|cuesta\w*|costaba\w*|por|precio|sale|ahora|antes|vale)(?:{_GAP}[^\W\d]+){{0,3}}{_GAP}$"
)
_NUMBER = re.compile(r"(?<![\w.,])(?:\d{1,3}(?:[. ]\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?)(?![\w%\"°]|[.,]\d)")
# Lo que puede seguir a un precio. Cualquier otra palabra es lo que cuenta el número («30 ms»).
_NOT_A_UNIT = frozenset(
    "a ahora al antes aqui con cuando desde durante el en envio esta este frente gracias gratis hasta hoy incluido iva "
    "la lo mas menos nos o para pero por que se segun si sin solo te tras y ya".split()
)


def quotes_offer(text: str, *, prices: Iterable[Decimal], coupon: str | None) -> bool:
    """`prices`: los que ha tenido la ficha, para reconocerlos aunque no lleven símbolo."""
    text = _plain(_URL.sub(" ", text))
    if any(pattern.search(text) for pattern in (_AMOUNT, _DISCOUNT, _COUPON, _CLAIM)):
        return True
    code = _plain(coupon or "").strip()
    if code and re.search(rf"(?<!\w){re.escape(code)}(?!\w)", text):
        return True
    # También redondeados: «se queda en 70» por 69,99.
    known = {value for price in prices for value in (price, math.floor(price), math.ceil(price))}
    return any(
        _value(found.group()) in known and _LEADS.search(text[:found.start()]) and not _unit_after(text[found.end():])
        for found in _NUMBER.finditer(text)
    )


def _plain(text: str) -> str:
    """Sin acentos, en minúsculas y con los signos y espacios corrientes."""
    text = unicodedata.normalize("NFKD", text).translate({0x2212: "-", 0x2013: "-", 0x066A: "%"})
    return "".join(c for c in text if not unicodedata.combining(c)).lower()


def _value(number: str) -> Decimal:
    if re.fullmatch(r"\d{1,3}(?:[. ]\d{3})+(?:,\d+)?", number):
        number = re.sub(r"[. ]", "", number)
    return Decimal(number.replace(",", "."))


def _unit_after(rest: str) -> bool:
    word = re.match(r"\s+%|\s+([^\W\d]+)", rest)
    return bool(word) and word.group(1) not in _NOT_A_UNIT
