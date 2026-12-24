"""Los textos del dueño cuando el precio ha cambiado antes de publicar (ADR-034).

Lo que cita la oferta con claridad («70 €», «Ahorras 30 €», «-30 %») se pone al día. Lo que
podría ser falso y no se sabe corregir («por menos de 70 €», «mínimo histórico») se quita, solo
esa frase, y se devuelve para enseñarlo en el panel."""

import math
import re
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal

from app.modules.deal_autopilot.domain.ficha_text import CLAIM, plain, quotes_offer, unit_after
from app.modules.telegram.application.post_generator import strip_price_lines
from app.modules.telegram.application.reprice import may_quote_old_price


class PriceInTitle(Exception):
    def __init__(self) -> None:
        super().__init__(
            "El precio ha cambiado y el título habla de la oferta: corrígelo y vuelve a programarlo"
        )


@dataclass(frozen=True)
class Quote:
    price: Decimal
    previous: Decimal | None
    discount: int | None

    @property
    def savings(self) -> Decimal | None:
        return self.previous - self.price if self.previous and self.previous > self.price else None


_NUMBER = r"\d{1,3}(?:[.\s]\d{3})+(?:,\d{1,2})?|\d+(?:[.,]\d{1,2})?"
_AMOUNT = re.compile(
    rf"(?<![\w.,'’*–−-])(?P<sign>[–−-]\s?)?(?P<number>{_NUMBER})(?P<gap>\s*)(?P<unit>€|euros?\b|eur\b|%|por\s*ciento\b)", re.I
)
_FILLER = r"(?:(?:de|del|un|una|unos|en|a|los|por)\s+){0,2}$"
_SAVING_BEFORE = re.compile(
    r"\b(?:(?:ahorr\w*|descuentos?|rebaj\w*|dto\.?|baja\w*)\s+|(?:ahorro|descuento|dto\.?)\s*:\s*)(?:(?:de|del|un|en)\s+){0,2}$", re.I
)
_SAVING_AFTER = re.compile(r"\s*(?:de\s+)?(?:menos|descuento|ahorro|rebaja|dto|off)\b", re.I)
# Con un ahorro igual al precio, «te ahorras nada menos que 50 €» no se sabe cuál de los dos cita.
_ABOUT_SAVING = re.compile(r"\b(?:ahorr|descuent|dto|rebaj|quit|menos)", re.I)
_PRICE_BEFORE = re.compile(
    r"\b(?:precio(?:\s+\w+){0,2}?|cuesta\w*|vale\w*)\W{1,3}(?:(?:de|en|por|a|solo|sólo|ahora)\s+){0,3}$", re.I
)
# «Por menos de 70 €», «casi un 30 %»: con otra cifra puede dejar de ser verdad.
_VAGUE_BEFORE = re.compile(
    rf"\b(?:menos|m[aá]s|debajo|encima|casi|hasta|desde|bajo|cerca|inferior\w*|superior\w*|mayor\w*|sobre|unos"
    rf"|partir|ronda\w*|alrededor|aprox\w*|env[ií]os?|lleg\w*|devoluci[oó]n|reembolso|regalo)\W{{1,3}}{_FILLER}", re.I
)
# El precio de otro día o de otro producto.
_PAST_BEFORE = re.compile(
    r"\b(?:ayer|antes(?!\s+de\s+que)|costaba\w*|cost[oó]|estaba\w*|estuvo|anterior\w*|val[ií]an?)\b"
    r"(?:(?!\bahora\b|\bhoy\b|\beuros?\b)[^€])*$", re.I
)
_NOT_PRICE_AFTER = re.compile(r"\s*(?:de|en)\s+(?:reembolso|devoluci[oó]n|regalo|saldo|cashback)\b|\s*aparte\b", re.I)
# «Envío gratis a partir de 70 €» sigue siendo verdad con otro precio.
_THRESHOLD_BEFORE = re.compile(
    r"\b(?:env[ií]os?|pedidos|compras)(?:\s+(?:gratis|gratuitos?|en|de|para|pedidos|compras))*\s+(?:a\s+partir\s+de|desde|superior\w*\s+a|mayor\w*\s+(?:de|a|que)|m[aá]s\s+de)\s+$", re.I
)
# El importe depende de algo más que el precio.
_CONDITION = re.compile(r"cup[oó]n|c[oó]digo|\bal\s+mes\b|/\s*mes|mensual|a\s+plazos|cuotas?\b|financ|cada\s+un[oa]|unidad", re.I)
# «Un 30 % menos de consumo» no habla de la oferta.
_OF_ANOTHER = re.compile(
    r"\s*(?:(?:de\s+)?(?:menos|ahorro)\s+)?(?:de|en|del)\s+(?!(?:(?:el|la|su|tu|esta?|este)\s+)?"
    r"(?:descuento|ahorro|rebaja|dto|precio|pvp|compra|pedido|oferta|amazon)\b)", re.I
)
_URL = re.compile(r"https?://\S+")
_INNOCENT = re.compile(
    rf"calidad\W{{0,3}}precio|\bprecis\w*|\bprecios[oa]\w*|#\w+"
    rf"|(?<![\w.,])(?:{_NUMBER})\s?(?:[km]?w|[kw]+h|[mw]ah|v|[kmg]?hz|[kmgt]b|gbps|mbps|[cmk]?m|mm|ml|cl|l|k?g|db|ms|h|horas?|min"
    r"|minutos?|dias?|meses|anos?|pulgadas|pcs|piezas|unidades|bits?|mp|mpx|dpi|ppp|fps|rpm|nits|lm|lumenes|bares|pa)\b"
)
_WORDED = re.compile(r"\b(?!cien\b)[^\W\d]+\s+(?:euros|por\s*ciento)\b")
_SLANG = re.compile(r"\d\s*(?:eurazos|pavos)\b")
_LOWEST = re.compile(r"\bminimo\s+de\s+siempre|\bprecio\s+historico|\bmas\s+bajo\s+(?:del\s+ano|de\s+siempre)")
_COUPON = re.compile(r"\bcupon(?:es)?\b|\bcodigos?\b")
_SENTENCE = re.compile(r"(?<=[.!?…])([*_»\")]*\s+)")
_BULLET = re.compile(r"\s*(?:✏️?\s*|[-*•]\s+|\d+[.)]\s+)?")
# En un título, un precio sin símbolo: «a solo 70», «Oferta: 49,99».
_BARE_PRICE = re.compile(
    rf"(?P<lead>\b(?:(?<!\d\s)a|por|sol[oa]|sólo|oferta|chollo|precio|ahora|en)\W{{1,3}})(?P<number>{_NUMBER})"
    r"(?=\s*(?:$|[!,;:)\]|–]|\.(?!\d)|-\s))", re.I
)
# Donde un título pone el precio. «iPhone 15» o «pack de 15» no lo son.
_PRICE_PLACE = re.compile(r"(?:^|\s-\s|[|(]|:\s|\b(?:a|por|sol[oa]|oferta|chollo|precio|ahora|en|queda|sale|cuesta|vale)\s)\W*$")
_BARE_NUMBER = re.compile(rf"(?<![\w.,-])(?:{_NUMBER})(?![\w%]|[.,]\d)")

Doubt = Callable[[str, Quote], bool]


def telegram_text(text: str, old: Quote, new: Quote) -> tuple[str, list[str]]:
    """Sin sus líneas de precio: van en la tarjeta y, si no sale, `deal_photo` las añade al día."""
    updated, removed = _update(strip_price_lines(text), old, new, _may_quote)
    return updated.strip(), removed


def web_text(text: str, old: Quote, new: Quote) -> tuple[str, list[str]]:
    return _update(text, old, new, lambda probe, quote: _quotes(probe, quote) or _bare_figure(probe, quote, percent=r"\(\s*{}\s*%\s*\)"))


def title_text(title: str, old: Quote, new: Quote) -> str:
    """Un título no se recorta: si no se puede corregir, el chollo no sale."""
    title = _BARE_PRICE.sub(
        lambda bare: bare["lead"] + _money(new.price) if _value(bare["number"]) == old.price else bare[0], title,
    )
    shown, probe = _put_up_to_date(title, old, new)
    if _quotes(probe, old) or _bare_figure(probe, old):
        raise PriceInTitle()
    return shown


def _update(text: str, old: Quote, new: Quote, doubt: Doubt) -> tuple[str, list[str]]:
    lines, removed = [], []
    for line in text.split("\n"):
        if line.startswith("🍄"):
            lines.append("🍄" + title_text(line.removeprefix("🍄"), old, new))
            continue
        if line.lstrip().startswith("🚚"):
            lines.append(line)
            continue
        start = _BULLET.match(line).end()
        kept, dropped = "", []
        pieces = _SENTENCE.split(line[start:])
        for sentence, space in zip(pieces[::2], [*pieces[1::2], ""], strict=True):
            shown, probe = _put_up_to_date(sentence, old, new)
            if doubt(probe, old):
                dropped.append(sentence.strip())
            else:
                kept += shown + space
        removed += dropped
        if not dropped:
            lines.append(line[:start] + kept)
        elif kept.strip("*_ "):
            if kept.count("**") % 2:  # la negrita se cerraba en lo que se ha quitado
                kept = kept.replace("**", "")
            lines.append(line[:start] + kept.rstrip())
    updated = "\n".join(lines)
    return (re.sub(r"\n{3,}", "\n\n", updated) if removed else updated), removed


def _put_up_to_date(text: str, old: Quote, new: Quote) -> tuple[str, str]:
    """El texto con las cifras claras al día y, para buscar lo dudoso, lo que queda sin ellas."""
    shown, probe, done, probed = "", "", 0, 0
    conditional = _CONDITION.search(text) is not None
    urls = [url.span() for url in _URL.finditer(text)]
    for found in _AMOUNT.finditer(text):
        if any(start <= found.start() < end for start, end in urls):
            continue
        before, after = text[:found.start()], text[found.end():]
        saving = _SAVING_BEFORE.search(before)
        saving_after = _SAVING_AFTER.match(after)
        percent = found["unit"] == "%" or found["unit"].lower().startswith("por")
        # «Echo Dot - 70 €»: con espacio, el guion solo separa.
        minus = found["sign"] and (percent or not found["sign"][-1].isspace())
        about_saving = bool(minus or saving or saving_after)
        vague = conditional or _VAGUE_BEFORE.search(before)
        value = _value(found["number"])
        if percent:
            if not about_saving or _OF_ANOTHER.match(after):
                fresh = found["number"] if value != old.discount or _OF_ANOTHER.match(after) else None
            else:
                fresh = None if vague else _swap(value, old.discount, new.discount, str(new.discount))
        elif _THRESHOLD_BEFORE.search(before):
            fresh = found["number"]
        elif vague or _NOT_PRICE_AFTER.match(after):
            fresh = None
        elif old.price and value == old.previous:
            fresh = found["number"]
        elif about_saving:
            fresh = new.savings and _swap(value, old.savings, new.savings, _money(new.savings))
        elif _PAST_BEFORE.search(before) or (value == old.savings and _ABOUT_SAVING.search(text)):
            fresh = None
        else:
            fresh = _swap(value, old.price, new.price, _money(new.price))
        if not fresh:
            continue
        lead = saving or _PRICE_BEFORE.search(before)
        shown += f"{text[done:found.start()]}{found['sign'] or ''}{fresh}{found['gap']}{found['unit']}"
        done = found.end()
        probe += text[probed:max(probed, lead.start() if lead else found.start())] + " "
        probed = done + (saving_after.end() if saving_after else 0)
    probe = _INNOCENT.sub(" ", plain(_URL.sub(" ", probe + text[probed:])))
    if new.price < old.price:
        probe = _LOWEST.sub(" ", CLAIM.sub(" ", probe))  # más barato aún: sigue siendo verdad
    return shown + text[done:], probe


def _swap(value: Decimal, old, new, shown: str) -> str | None:
    """Solo si es justo la cifra de antes o la de ahora: una redondeada no se sabe corregir."""
    return shown if value in (old, new) else None


def _may_quote(probe: str, old: Quote) -> bool:
    return may_quote_old_price(probe, old_price=old.price, previous_price=old.previous, old_discount=old.discount)


def _quotes(probe: str, old: Quote) -> bool:
    prices = (old.price,) if old.price else ()
    if any(pattern.search(probe) for pattern in (_WORDED, _SLANG, _LOWEST)):
        return True
    return quotes_offer(_COUPON.sub(" ", probe), prices=prices, coupon=None)


def _bare_figure(
    probe: str, old: Quote, percent: str = r"(?<![\d.,]){}\s*%\s*(?:$|[!.,;:)\]|-])",
) -> bool:
    """¿Queda en un título o en la web el precio, el ahorro o el porcentaje de antes sin su símbolo?"""
    if old.discount and re.search(percent.format(old.discount), probe):
        return True
    for found in _BARE_NUMBER.finditer(probe):
        before = probe[:found.start()]
        # Con dos decimales y la misma cifra no es un modelo: «Echo Dot 49,99».
        exact = re.search(r"[.,]\d\d$", found.group()) and _value(found.group()) == old.price
        amounts = [old.price] if exact or _PRICE_PLACE.search(before) else []
        if _SAVING_BEFORE.search(before):
            amounts += [old.savings or 0, Decimal(old.discount or 0)]
        rounded = {n for amount in amounts if amount for n in (amount, math.floor(amount), math.ceil(amount))}
        if _value(found.group()) in rounded and not unit_after(probe[found.end():]):
            return True
    return False


def _value(number: str) -> Decimal:
    if re.fullmatch(r"\d{1,3}(?:[.\s]\d{3})+(?:,\d{1,2})?", number):
        number = re.sub(r"[.\s]", "", number)
    return Decimal(number.replace(",", "."))


def _money(amount: Decimal) -> str:
    whole, _, cents = f"{amount:,.2f}".partition(".")
    whole = whole.replace(",", ".")
    return whole if cents == "00" else f"{whole},{cents}"
