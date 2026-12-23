"""Carrusel de la portada del blog: cuántos artículos salen y desde cuándo cuentan
sus datos. Primero van los destacados a mano; los huecos se completan con artículos
que no están en la primera página de la lista."""

HIGHLIGHTS_SIZE = 4

# Un artículo se ordena por me gusta y visitas cuando llega a uno de los dos mínimos.
# Por debajo, unas pocas visitas decidirían el orden y cambiaría cada día: completa
# por antigüedad, el más antiguo primero.
MIN_LIKES = 5
MIN_VIEWS = 50
