# Carrusel de destacados del blog

Los 4 artículos que salen arriba en `/blog`. Los elige la API; la web solo los pinta.

## Qué artículos salen

1. Los marcados como **Artículo destacado** en el panel. Si hay más de 4, los más recientes; los demás se quedan en la lista.
2. Los huecos se completan con artículos que **no están en la primera página** de la lista:
   - primero los que tienen datos suficientes (`MIN_LIKES` = 5 me gusta o `MIN_VIEWS` = 50 visitas), por me gusta y, a igualdad, por visitas;
   - después los demás, **el más antiguo primero**. Así no cambia con cada visita ni con cada artículo nuevo.

Las constantes están en `buenchollo-api/app/modules/blog/domain/highlights.py`. El 2026-12-23 ningún artículo pasaba de 2 me gusta y
9 visitas, así que hoy se completa por antigüedad.

El publicador automático no marca destacados. Marcar o desmarcar la casilla no cambia «Actualizado el».

## Cómo encaja con la lista

`GET /v1/blog/posts?highlights=true` devuelve los del carrusel en `highlights` (solo en la página 1) y los quita de `items` y de `total`
en **todas** las páginas: entre el carrusel y las páginas, cada artículo sale una vez. Con búsqueda, categoría o `featured`, el parámetro no
hace nada y la lista sale completa. Sin el parámetro (RSS, portada, `llms.txt`, webs anteriores) la respuesta es la de siempre con
`highlights: []`.

Web y API se publican en cualquier orden: la API anterior ignora el parámetro y la web enseña la lista completa sin carrusel; la web anterior
no lo pide.

## La web

`FeaturedCarousel.tsx`, sobre `components/ui/carousel.tsx` (Embla, ya en el proyecto). Pasa solo cada 7 s; se detiene con el ratón encima,
con el foco del teclado, al arrastrar, con su botón de pausa y con «reducir movimiento». Los artículos ocultos van con `inert`. Solo la
primera portada está en el HTML, con prioridad; la siguiente se pide al acabar de cargar la página, y el resto según avanza o al usarlo.

## Limpieza de los destacados antiguos (una vez)

Hecha el 2026-12-23; resultado en [`PROJECT_STATUS.md`](../../PROJECT_STATUS.md).

`scripts/blog_featured.py` deja marcados solo WiFi Mesh 7, destructoras de papel y altavoces Bluetooth, y desmarca los demás, también
borradores y programados. No cambia `updated_at`. Ejecutarlo **después** de desplegar la API y reiniciar el scheduler: con el código
anterior, el publicador seguiría marcando artículos nuevos.

```bash
D="sudo -n /volume1/@appstore/ContainerManager/usr/bin/docker exec buenchollo-api python scripts/blog_featured.py"
$D                                                          # simulación: solo lee
$D --apply --backup backups/blog-destacados-<fecha>.json    # guarda la copia y aplica
$D --undo --backup backups/blog-destacados-<fecha>.json     # deshacer
```

La copia nunca se sobrescribe. Si falta uno de los tres artículos, no cambia nada. Deshacer respeta lo que se haya cambiado a mano después.
