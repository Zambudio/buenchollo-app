from app.core.exceptions import ValidationError
from app.core.personal_data import decode, looks_personal
from app.core.text import normalize
from app.modules.deals.domain.text_search import MAX_QUERY_LENGTH, MAX_TERMS, terms

_NOT_A_PRODUCT = "Escribe el nombre o el modelo del producto que buscas."


class InvalidSearchError(ValidationError):
    """El texto no se puede enviar a las tiendas."""


def clean_query(raw: str) -> str:
    """Texto normalizado (también clave de la caché). Rechaza lo que no es una
    búsqueda y lo que puede ser un dato personal: el texto sale hacia Amazon."""
    if len(raw) > MAX_QUERY_LENGTH:
        raise InvalidSearchError("La búsqueda es demasiado larga. Prueba solo con la marca y el modelo.")
    text = decode(raw)
    if looks_personal(text):
        raise InvalidSearchError(_NOT_A_PRODUCT)
    query = normalize(text)
    if len(query.split()) > MAX_TERMS:
        raise InvalidSearchError("La búsqueda es demasiado larga. Prueba solo con la marca y el modelo.")
    if not any(len(token) >= 2 and token not in ("de", "del", "la", "las", "el", "en") for token, _ in terms(query)):
        raise InvalidSearchError(_NOT_A_PRODUCT)
    return query
