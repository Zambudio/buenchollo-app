"""¿Lo que devuelve una tienda es lo que se busca? Regla prudente: ante la duda, no.

Parte de la regla del buscador de chollos (todas las palabras, modelos y capacidades
exactos, ADR-030) y además descarta otra versión del mismo modelo (S25 ≠ S25 Ultra),
los accesorios «para» ese producto y los equipos que solo lo llevan dentro. Nunca
agrupa: cada artículo se enseña con su propio título.
"""

import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from decimal import Decimal

from app.core.text import normalize
from app.modules.deal_autopilot.domain.identity import display_title
from app.modules.deal_autopilot.domain.rules import is_accessory
from app.modules.deals.domain.text_search import VARIANTS, suggest_corrections, terms

_VERSIONS = VARIANTS | frozenset("active classic edge flip fold ultimate".split())
# Tipos de producto con muchos nombres: si ninguna ficha usa el que han escrito, no cuenta.
GENERIC_WORDS = frozenset(
    "altavoz cascos grafica laptop movil moviles notebook ordenador pantalla portatil raton reloj smartphone "
    "smartwatch tablet tele telefono television televisor tv".split()
)
_ACCESSORY_CATEGORY = re.compile(r"^(?:accesorios?|cables ?accesorios|carcasas y docks|fundas|protectores|soportes)\b")
_FOR = re.compile(r" (?:para|compatibles?|for) ")
_SYSTEM = re.compile(
    r"\b(?:portatiles|p cs|coolpc|icue certified|pack hardware|laptop|notebook|ordenador|mini pc|portatil gaming|"
    r"pc (?:gaming|gamer|sobremesa))\b"
)
_SYSTEM_WORDS = frozenset("coolpc laptop notebook ordenador ordenadores pc portatil portatiles sobremesa torre".split())
_NAME_WORDS = 4
# «1TB», «65w» o «27» son medidas; «s25», «990» o «1000xm5», modelos.
_MEASURE = re.compile(r"[0-9]{1,2}|[0-9.]+(?:gb|tb|mb|w|hz|mhz|mah|mm|cm|mp|k|g)")
_THOUSAND_GB = re.compile(r"\b([1-8])(?:000|024) ?gb\b")
_GLUED = re.compile(r"[a-z0-9]+")
# «Cargador iPhone 15» y las fundas de estas marcas no siempre dicen «para» ni «funda».
_SPARE_START = re.compile(r"(?:baterias?|cargador(?:es)?|caja vacia)\b")
# «gan 65w» y «power bank» ya dicen que se busca un cargador o una batería.
_POWER_PRODUCT = re.compile(r"\b(?:gan|power ?bank)\b")
_POWER = re.compile(r"\b[0-9]+ ?(?:w|mah)\b")
# Lo que puede acompañar a la potencia de un cargador. Otra palabra es el aparato: «xiaomi 5000mah».
_CHARGING_WORDS = frozenset("usb usbc c tipo type pd qi magsafe carga rapida rapido inalambrica puerto puertos".split())
_CASE_BRANDS = frozenset("esr nillkin otterbox ringke spigen uag".split())
# PS5 y PlayStation 5 son lo mismo.
_PLAYSTATION = re.compile(r"\b(?:ps|play ?station) ?([2-5])\b")
_CONSOLE = r"(?:ps[2-5]|play ?station ?[2-5]|nintendo switch|xbox series|steam deck)\b"
# La búsqueda entera es la consola y su versión: «god of war ps5» busca el juego. «switch» a secas no vale,
# también es un conmutador de red.
_NAMES_CONSOLE = re.compile(
    r"(?:(?:consola|microsoft|sony|valve) )*"
    r"(?:ps ?[2-5]|play ?station ?[2-5]|nintendo switch(?: 2)?|switch (?:2|oled|lite)|xbox(?: series)?(?: [xs])?|steam deck)"
    r"(?: (?:consola|pro|slim|oled|lite|digital|con|lector|disco|edicion|edition|estandar|standard|blanc[oa]|negr[oa]|[0-9]+ ?[gt]b))*"
)
_CONSOLE_MAKERS = frozenset("consola consolas microsoft nintendo play playstation sony station valve".split())
_CONSOLE_START = re.compile(rf"(?:(?:consola|microsoft|sony|valve) )*{_CONSOLE}")
_NOT_CONSOLE = re.compile(r"\b(?:dualsense|dualshock|joy con|mandos?|portal|volante|vr2?)\b")
# «Ordenador portátil» es el portátil; «pantalla portátil», su recambio.
_PRODUCT_START = GENERIC_WORDS - {"pantalla"}
_ADD_ON = re.compile(r"\b(?:adaptador(?:es)?|adapter|baterias?|cables?|candados?|cargador(?:es)?|lock|recambios?|repuestos?)\b")
# «TV», «Smart TV» y «Televisor» son lo mismo.
_TV = re.compile(r"\b(?:smart ?)?(?:tv|tele|television|televisor(?:es)?)\b")
# Muchas tiendas dan por nuevo lo reacondicionado y solo lo dice el título.
_NOT_REFURBISHED = re.compile(r"\bno (?:(?:es|son) )?reacondicionad[oa]s?\b")
_REFURBISHED = re.compile(r"\b(?:re(?:a?condicionad[oa]s?|newed|furbished)|seminuev[oa]s?|segunda mano)\b")
# Ningún juego llega; ninguna consola actual baja.
CONSOLE_MIN_PRICE = Decimal(150)


@dataclass(frozen=True)
class Article:
    title: str
    brand: str = ""
    category: str = ""


class _Query:
    def __init__(self, text: str, corrections: dict[str, list[str]] | None, ignored: Collection[str]) -> None:
        text = _normalize(text)
        kept = " ".join(word for word in text.split() if word not in ignored) or text
        self.terms = [(token, re.compile(pattern)) for token, pattern in search_terms(kept, corrections)]
        words = _PLAYSTATION.sub(r"ps\1", text).split()
        self._words = frozenset(words)
        self._compact = "".join(words)
        self._wants_accessory = is_accessory(text)
        self._wants_system = not _SYSTEM_WORDS.isdisjoint(words)
        self._wants_power = _wants_power(text)

    def accepts(self, article: Article) -> bool:
        title, brand, category = _normalize(article.title), normalize(article.brand), normalize(article.category)
        # «Almacenamiento HDD y SSD» no dice cuál de los dos es.
        everything = f"{title} {brand} {category.replace('hdd y ssd', '')}"
        for token, pattern in self.terms:
            # La categoría no arregla otra versión: «PlayStation 5 Pro» está en «Playstation 5».
            # Ni otra variante: «Galaxy S26 | S26+ | S26 FE» es la categoría de los tres.
            text = title if token in VARIANTS or pattern.search(title) else everything
            if not any(self._same_version(token, text, m.end()) for m in pattern.finditer(text)):
                return False

        own = [pattern for _, pattern in self.terms if not pattern.search(brand)]
        if not own:
            return True  # solo han buscado la marca
        name = _without(title, brand)
        if not self._wants_accessory:
            last_category = normalize(article.category.rstrip(" >").split(">")[-1])
            if _ACCESSORY_CATEGORY.match(last_category) or is_accessory(article.title.split(" con ")[0]):
                return False
            if self._is_spare(title, name, brand):
                return False
            head = _FOR.split(f" {name} ")[0]
            if head.strip() and head.strip() != name and not any(p.search(head) for p in own):
                return False
        if not self._wants_system and not self._models_in(_normalize(display_title(article.title))):
            return False
        if not self._wants_system and _SYSTEM.search(f"{category} {_FOR.split(title)[0]}"):
            start = " ".join(name.split()[:_NAME_WORDS])
            return any(p.search(start) for p in own)
        return True

    def _is_spare(self, title: str, name: str, brand: str) -> bool:
        if not self._words.isdisjoint(brand.split()):
            return False  # «anker 737» sí busca un cargador
        spare = _SPARE_START.match(name)
        return title.split()[0] in _CASE_BRANDS or bool(
            spare and not self._wants_power and self._words.isdisjoint(spare.group().split())
        )

    def _models_in(self, name: str) -> bool:
        """El modelo va en el nombre, no entre las características: hay auriculares ULT
        Wear que anuncian «WH-1000XM5 procesador»."""
        return all(
            pattern.search(name) for token, pattern in self.terms
            if any(char.isdigit() for char in token) and not _MEASURE.fullmatch(token)
        )

    def _same_version(self, token: str, text: str, end: int) -> bool:
        """Tras un modelo o un número no puede venir algo que lo cambie («Ti», «Ultra», «X3D»)."""
        if not any(char.isdigit() for char in token) and token not in VARIANTS:
            return True
        glued = _GLUED.match(text, end)
        suffix = glued.group() if glued else ""
        if suffix and not self._harmless(token, suffix):
            return False
        following = text[end + len(suffix):].split(maxsplit=1)
        return not following or following[0] not in _VERSIONS or following[0] in self._words

    def _harmless(self, token: str, suffix: str) -> bool:
        if f"{token}{suffix}" in self._compact or suffix in ("gb", "tb", "mb", "hz", "mhz", "w", "mm", "cm", "mah"):
            return True
        # Referencias largas de fabricante: S32DG702 y S32DG702EU son el mismo artículo.
        return len(token) >= 7 and sum(char.isalpha() for char in token) >= 2


def search_terms(text: str, corrections: dict[str, list[str]] | None = None) -> list[tuple[str, str]]:
    """Las expresiones del buscador de chollos (ADR-030) con dos ajustes: PS5 también es
    PlayStation 5, y una palabra corta va al principio («ipad» no es «disipador»)."""
    result = []
    for token, pattern in terms(_PLAYSTATION.sub(r"ps\1", text), corrections):
        if re.fullmatch("ps[2-5]", token):
            pattern = rf"(?<![a-z])(?:ps|play ?station) ?{token[-1]}(?![0-9])"
        elif token.isalpha() and len(token) in (3, 4) and token not in VARIANTS:
            pattern = f"(?<![a-z])(?:{pattern})"
        result.append((token, pattern))
    return result


def is_generic(query: str) -> bool:
    """«lavadora» o «macbook air»: sin modelo ni medida, los recambios baratos taparían el producto. Quien busca
    el accesorio («soporte monitor») ya lo tiene por precio."""
    text = normalize(query)
    return not any(char.isdigit() for char in text) and not is_accessory(text) and not _ADD_ON.search(text)


def main_product_pattern(
    query: str, corrections: dict[str, list[str]] | None = None, *, trust_category: bool = True
) -> str:
    """Preselección en la base de datos de lo que puede cumplir `is_main_product`: lo buscado, al principio del
    título o en la última categoría. Sin ella habría que traerse miles de recambios."""
    words = "|".join(f"(?:{pattern})" for _, pattern in search_terms(normalize(query), corrections))
    if _TV.search(normalize(query)):
        words += "|(?<![a-z0-9])(?:tv|tele)(?![a-z0-9])"
    start = rf"^(?:\S+ ){{0,3}}(?:{words})"
    return rf"{start}|(?:{words})[a-z]*(?: [a-z]+)?$" if trust_category else start


def is_main_product(
    query: str, article: Article, corrections: dict[str, list[str]] | None = None, *, trust_category: bool = True
) -> bool:
    """El producto y no algo para él: el título empieza por lo buscado («Lavadora Balay…», no «Aro puerta
    lavadora Balay…») o por la marca, si está en su categoría («Logitech B100», en «Ratones»).

    `trust_category=False` en los marketplaces, donde cada vendedor elige la categoría: hay maletines en
    «Portátiles». Ahí el título también tiene que decirlo."""
    title, brand = _TV.sub("televisor", normalize(article.title)), normalize(article.brand)
    wanted = search_terms(_TV.sub("televisor", normalize(query)), corrections)
    patterns = [re.compile(pattern) for _, pattern in wanted]
    own = [p for p in patterns if not p.search(brand)]
    if not own:
        # Solo han buscado la marca: todo lo suyo vale, por precio.
        whole = all(any(p.fullmatch(word) for p in patterns) for word in brand.split())
        if whole or title.startswith(brand):
            return True
        own, brand = patterns, ""  # el vendedor «PORTATIL MOVIL» no es una marca de portátiles
    if _ADD_ON.search(title.split(" con ")[0]):
        return False
    words = _without(title, brand).split()
    while words and words[0] in _PRODUCT_START and not any(p.match(words[0]) for p in own):
        words.pop(0)
    in_title = all(p.search(title) for p in own)
    if in_title and any(p.match(" ".join(words)) for p in own):
        return True
    category = normalize(article.category.rstrip(" >").split(">")[-1])
    if not brand or not title.startswith(brand) or not all(p.search(category) for p in own):
        return False
    # «Discos Duros Externos» son discos duros; «Combos Teclado Ratón» no son teclados.
    exact = any(p.match(category) for p in own) and len(category.split()) <= len(own) + 1
    return in_title or (trust_category and exact)


def is_refurbished(title: str) -> bool:
    return bool(_REFURBISHED.search(_NOT_REFURBISHED.sub(" ", normalize(title))))


def names_console(query: str) -> bool:
    return bool(_NAMES_CONSOLE.fullmatch(normalize(query)))


def wants_console(query: str) -> bool:
    """¿Va la consola delante? Si se busca ella o solo su marca, no uno de sus juegos o mandos."""
    return names_console(query) or _CONSOLE_MAKERS.issuperset(normalize(query).split())


def is_console(title: str, price: Decimal | None) -> bool:
    """La consola, no un juego o un mando: el título empieza por ella y cuesta como tal."""
    name = normalize(title.split("+")[0])  # «consola + mando» sigue siendo la consola
    return (
        price is not None and price >= CONSOLE_MIN_PRICE
        and bool(_CONSOLE_START.match(name)) and not _NOT_CONSOLE.search(name)
    )


def _wants_power(text: str) -> bool:
    """Una potencia o una capacidad sueltas («65w usb c»), no las de un aparato («galaxy s24 4000mah»)."""
    rest = _POWER.sub(" ", text)
    return bool(_POWER_PRODUCT.search(text)) or (rest != text and _CHARGING_WORDS.issuperset(rest.split()))


def _normalize(text: str) -> str:
    return _THOUSAND_GB.sub(r"\1tb", normalize(text))


def _without(title: str, brand: str) -> str:
    drop = set(brand.split())
    return " ".join(word for word in title.split() if word not in drop)


def matching_articles(
    query: str,
    articles: Sequence[Article],
    corrections: dict[str, list[str]] | None = None,
    ignored: Collection[str] = (),
) -> list[Article]:
    """Los artículos que son lo que se busca, en el mismo orden."""
    wanted = _Query(query, corrections, ignored)
    return [article for article in articles if wanted.accepts(article)]


def relaxations(query: str, vocabulary: set[str]) -> tuple[dict[str, list[str]], set[str]]:
    """Correcciones de erratas y nombres genéricos que se pueden ignorar, según las
    palabras que sí usa la tienda."""
    corrections = suggest_corrections(query, vocabulary)
    return corrections, {
        word for word in normalize(query).split()
        if word in GENERIC_WORDS and word not in vocabulary and word not in corrections
    }


def words_of(articles: Sequence[Article]) -> set[str]:
    return {word for a in articles for word in normalize(f"{a.title} {a.brand}").split()}
