"""Qué es el «precio anterior» de un chollo automático (`deals.price_reference_type`).

Solo lo escribe el publicador automático. Los chollos manuales no llevan ninguno
de estos valores y se siguen presentando igual que siempre."""

AMAZON_LIST_PRICE = "amazon_list_price"  # recomendado: no consta que se haya cobrado
AMAZON_WAS_PRICE = "amazon_was_price"  # el que Amazon dice haber cobrado antes
OWN_PRICE_HISTORY = "own_price_history"  # visto en nuestro historial
AUTOMATIC_REFERENCES = frozenset({AMAZON_LIST_PRICE, AMAZON_WAS_PRICE, OWN_PRICE_HISTORY})

RECOMMENDED_LABEL = "PVP recomendado"


def amazon_reference(basis: str | None) -> str:
    """Tipo según el `savingBasisType` de Amazon. Sin dato, recomendado."""
    return AMAZON_WAS_PRICE if (basis or "").upper() == "WAS_PRICE" else AMAZON_LIST_PRICE


def is_automatic_reference(reference: str | None) -> bool:
    return isinstance(reference, str) and reference in AUTOMATIC_REFERENCES


def is_recommended(reference: str | None) -> bool:
    return reference == AMAZON_LIST_PRICE


def has_recommended_price(deal) -> bool:
    return is_recommended(getattr(deal, "price_reference_type", None))
