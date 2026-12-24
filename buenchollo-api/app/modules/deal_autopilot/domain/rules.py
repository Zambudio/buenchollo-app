"""¿Es un buen chollo? Reglas puras: devuelven TODOS los filtros que no pasa,
para poder decir cuál es el que limita la cantidad."""

import math
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from app.modules.deal_autopilot.domain.brands import BrandList
from app.modules.deal_autopilot.domain.targets import Target
from app.modules.deals.domain.price_reference import AMAZON_LIST_PRICE, OWN_PRICE_HISTORY, amazon_reference

LIST_PRICE = "LIST_PRICE"
AMAZON_ES_MERCHANT_ID = "A1AT7YVPFBWXBL"

# Motivos (se muestran en el panel; ver FILTER_LABELS en la web).
NO_PRICE = "sin_precio"
NO_REFERENCE = "sin_precio_anterior"
NO_IMAGE = "sin_imagen"
NO_STOCK = "sin_stock"
NOT_NEW = "no_nuevo"
NOT_AMAZON = "no_amazon"
CHEAP = "precio_bajo"
LOW_DISCOUNT = "descuento_bajo"
HIGH_DISCOUNT = "descuento_excesivo"
INCONSISTENT = "descuento_incoherente"
INFLATED = "referencia_inflada"
NOT_BEST_PRICE = "no_mejora_historial"
UNKNOWN_BRAND = "marca_no_admitida"
ACCESSORY = "accesorio_o_recambio"
FOREIGN_TITLE = "titulo_en_otro_idioma"
ENDS_SOON = "termina_pronto"
SELLER_CHANGED = "cambio_de_vendedor"
REPEATED = "repetido"  # ya programado o publicado hace poco
OWNER_REMOVED = "retirado_a_mano"
ENDED = "ficha_sin_oferta"  # el dueño ha terminado la ficha del que vuelve

# Cuánto puede subir desde que se eligió.
MAX_RISE = 1.10


@dataclass(frozen=True)
class Offer:
    """Un producto recién leído de Amazon."""

    asin: str
    raw_title: str
    brand: str = ""
    parent_asin: str | None = None
    price: float | None = None
    previous_price: float | None = None
    amazon_discount: float | None = None
    basis_type: str = ""
    image_url: str = ""
    images: tuple[str, ...] = ()
    features: tuple[str, ...] = ()
    in_stock: bool = False
    condition: str = ""
    sold_by_amazon: bool = False
    seller_id: str | None = None
    shipping: str | None = None
    ends_at: datetime | None = None
    affiliate_url: str = ""

    @property
    def exact_discount(self) -> Decimal:
        """Porcentaje sin redondear, para comparar con los límites."""
        previous, price = Decimal(str(self.previous_price)), Decimal(str(self.price))
        return (previous - price) * 100 / previous

    @property
    def discount(self) -> float | None:
        """Porcentaje calculado con los precios reales, con un decimal (para
        mostrar y puntuar; los límites usan `exact_discount`)."""
        if not self.price or not self.previous_price or self.previous_price <= self.price:
            return None
        return round((self.previous_price - self.price) / self.previous_price * 100, 1)


@dataclass(frozen=True)
class PriceStats:
    """Precios propios vistos antes de hoy (un dato por día)."""

    days: int
    average: float
    minimum: float
    maximum: float
    span_days: int


@dataclass(frozen=True)
class SeenPrices:
    """Lo más caro que hemos visto el producto, en cualquiera de nuestros
    historiales, y desde cuándo lo seguimos."""

    days: int
    maximum: float
    span_days: int

    def merge(self, other: "SeenPrices | None") -> "SeenPrices":
        if other is None:
            return self
        return SeenPrices(max(self.days, other.days), max(self.maximum, other.maximum),
                          max(self.span_days, other.span_days))


@dataclass(frozen=True)
class Rules:
    min_price: float = 12.0
    min_discount: float = 20.0
    min_discount_expensive: float = 15.0
    expensive_from: float = 300.0
    max_discount: float = 50.0
    history_min_days: int = 5
    history_tolerance: float = 0.05
    # Como en Chollorreria: tres días vistos, dos semanas de seguimiento y ni una
    # vez a menos de un 15 % del precio anterior.
    inflated_min_days: int = 3
    inflated_min_span_days: int = 14
    inflated_gap: float = 0.15
    min_remaining: timedelta = timedelta(hours=2)

    @classmethod
    def from_settings(cls, s) -> "Rules":
        return cls(
            min_price=s.autopilot_min_price,
            min_discount=s.autopilot_min_discount,
            min_discount_expensive=s.autopilot_min_discount_expensive,
            expensive_from=s.autopilot_expensive_from,
            max_discount=s.autopilot_max_discount,
        )

    def minimum_for(self, previous_price: float) -> float:
        return self.min_discount_expensive if previous_price >= self.expensive_from else self.min_discount


# Lo que se vende «para» otro producto: no es un chollo llamativo.
_ACCESSORY_START = re.compile(
    r"^(?:\S+\s+){0,3}?(?:funda|fundas|carcasa|protector|protectores|cristal templado|correa|correas|recambio|recambios|"
    r"repuesto|repuestos|filtro|filtros|cartucho|cartuchos|toner|tinta|tintas|bolsa|bolsas|cepillo|cepillos|cabezales|"
    r"almohadillas|adaptador|cable|cables|soporte|pegatina|pegatinas|skin|kit de limpieza|kit de accesorios|"
    r"mando a distancia|capsulas|papel fotografico|estuche|pilas|bateria de repuesto|alfombrilla|garantia|suscripcion|"
    r"tarjeta regalo|accesorio|accesorios)\b"
)
_COMPATIBLE = re.compile(r"\b(?:compatible con|compatibles con|repuesto para|recambio para|funda para|accesorios? para)\b")


# Fichas de otro Amazon sin traducir. El inglés no cuenta: abunda en nombres de producto.
_FOREIGN = re.compile(
    r"\b(?:sans fil|souris|clavier|ecran|casque|ecouteurs|avec|senza fili|tastiera|cuffie|"
    r"kabellos\w*|tastatur|kopfhorer|maus|fur)\b"
)


def is_new(offer: Offer) -> bool:
    return not offer.condition or offer.condition.lower() in ("new", "nuevo")


def is_foreign(raw_title: str) -> bool:
    plain = "".join(c for c in unicodedata.normalize("NFKD", raw_title.lower()) if not unicodedata.combining(c))
    return bool(_FOREIGN.search(plain))


def is_accessory(raw_title: str) -> bool:
    plain = "".join(c for c in unicodedata.normalize("NFKD", raw_title.lower()) if not unicodedata.combining(c))
    head = re.split(r",\s|\s-\s|\|", plain)[0]
    return bool(_ACCESSORY_START.match(head) or _COMPATIBLE.search(head))


def seller_changed(expected: str | None, current: str | None) -> bool:
    """La búsqueda solo trae ofertas gestionadas por Amazon, pero después la API no
    dice quién gestiona cada una. Si sigue vendiendo el mismo, sigue valiendo; con
    otro vendedor ya no se sabe."""
    return current != AMAZON_ES_MERCHANT_ID and (current is None or current != expected)


def is_inflated(previous_price: float, rules: Rules, seen: SeenPrices | None) -> bool:
    """`<=` a propósito: el descuento mínimo más bajo también es del 15 %, así que
    ver la propia oferta nunca acerca el máximo a la referencia. Con `Decimal`: el
    límite exacto no puede depender del redondeo binario."""
    return (
        seen is not None
        and seen.days >= rules.inflated_min_days
        and seen.span_days >= rules.inflated_min_span_days
        and Decimal(str(seen.maximum)) <= Decimal(str(previous_price)) * (1 - Decimal(str(rules.inflated_gap)))
    )


def reference_type(offer: Offer, seen: SeenPrices | None) -> str:
    """Qué se puede decir del precio anterior: «antes» solo si consta."""
    reference = amazon_reference(offer.basis_type)
    if reference == AMAZON_LIST_PRICE and seen is not None and seen.maximum >= (offer.previous_price or 0) - 0.005:
        return OWN_PRICE_HISTORY
    return reference


def offer_problems(
    offer: Offer, rules: Rules, stats: PriceStats | None, now: datetime, seen: SeenPrices | None = None
) -> list[str]:
    """Problemas de la oferta en sí (los que pueden aparecer entre que se
    encuentra y se publica)."""
    problems = []
    if not offer.in_stock:
        problems.append(NO_STOCK)
    if not offer.price or offer.price <= 0:
        return [*problems, NO_PRICE]
    if offer.price < rules.min_price:
        problems.append(CHEAP)
    if offer.ends_at is not None and offer.ends_at < now + rules.min_remaining:
        problems.append(ENDS_SOON)
    if not offer.previous_price or offer.previous_price <= offer.price:
        return [*problems, NO_REFERENCE]
    discount = offer.discount or 0.0
    if offer.exact_discount < Decimal(str(rules.minimum_for(offer.previous_price))):
        problems.append(LOW_DISCOUNT)
    # Con un decimal: 24,99 € frente a 49,99 € (50,01 %) es mitad de precio, no un descuento inflado.
    if offer.exact_discount.quantize(Decimal("0.1"), ROUND_HALF_UP) > Decimal(str(rules.max_discount)):
        problems.append(HIGH_DISCOUNT)
    if offer.amazon_discount is not None and abs(offer.amazon_discount - discount) > 5:
        problems.append(INCONSISTENT)
    if is_inflated(offer.previous_price, rules, seen):
        problems.append(INFLATED)
    if stats is not None:
        if stats.days >= rules.history_min_days and offer.price > stats.average * (1 + rules.history_tolerance):
            problems.append(NOT_BEST_PRICE)
    return problems


def problems_of(
    offer: Offer, target: Target, rules: Rules, brands: BrandList, stats: PriceStats | None, now: datetime,
    seen: SeenPrices | None = None,
) -> list[str]:
    problems = offer_problems(offer, rules, stats, now, seen)
    if not offer.image_url:
        problems.append(NO_IMAGE)
    if not is_new(offer):
        problems.append(NOT_NEW)
    if not offer.sold_by_amazon:
        problems.append(NOT_AMAZON)
    if not brands.accepts(offer.brand):
        problems.append(UNKNOWN_BRAND)
    if not target.accessory and is_accessory(offer.raw_title):
        problems.append(ACCESSORY)
    if is_foreign(offer.raw_title):
        problems.append(FOREIGN_TITLE)
    return problems


TOP_BRAND_BONUS = 15.0


def score(offer: Offer, target: Target, brands: BrandList, stats: PriceStats | None) -> float:
    """Orden de la cola: calidad antes que porcentaje. Pesan la marca destacada y
    lo llamativo del tipo de producto; el descuento va de 15 a 50 puntos."""
    assert offer.price is not None and offer.previous_price is not None
    points = (offer.discount or 0.0) * 0.8
    points += min(14.0, 2.5 * math.log1p(offer.previous_price - offer.price))
    points += target.appeal
    if brands.is_top(offer.brand):
        points += TOP_BRAND_BONUS
    if offer.basis_type.upper() == LIST_PRICE:
        points -= 5  # precio recomendado: menos fiable que uno que se haya cobrado
    if stats is not None and stats.days >= 3 and offer.price <= stats.minimum:
        points += 8
    return round(points, 2)
