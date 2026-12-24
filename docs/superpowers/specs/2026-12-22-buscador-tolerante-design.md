# Buscador tolerante y registro de búsquedas sin resultado (fase 1)

- **Fecha:** 2026-12-22 · **Estado:** implementado y desplegado (#191, 2026-12-23) · **Decisión:** [ADR-030](../../adr/ADR-030-buscador-tolerante.md)
- **Fuera de alcance:** Amazon, Coolmod, proveedor de precios y botón «otras tiendas» (fases 2 y 3).

## Problema

`GET /v1/deals/page?search=` busca el texto literal dentro del título (`ILIKE '%…%'`). «airpods pro apple», «portatil»
o «airpds» no encuentran nada aunque el chollo exista, y nadie se entera de lo que la gente busca y no hay.

## Búsqueda

1. **Normalizar** título + marca y consulta igual: minúsculas, sin tildes, `10,9` = `10.9`, `10.000` = `10000`, `S24+` =
   `S24 Plus`, resto de signos como espacio. Se ignoran palabras vacías («de», «para», «con»…).
2. **Todas las palabras, en cualquier orden.** Una palabra de letras puede ir dentro de otra (`phone` → iPhone), como hoy.
3. **Números y modelos, exactos.** `8 GB` = `8GB`, pero no 128 GB; `S24` no es S25 ni S240; `iPhone 16` no casa con un
   iPhone 15 de 16 GB. `PS 5` = `PS5`.
4. **Erratas solo si no hay ninguna coincidencia exacta** en el catálogo visible, sin contar los filtros. Se corrigen
   únicamente palabras de letras que no existan en ningún título: 1 error con 5-7 letras y 2 con 8 o más (cambiar de orden
   dos letras vecinas cuenta como 1). Las palabras con cifras nunca se corrigen, ni las
   consultas con más de 3 palabras desconocidas.

Si hay resultados exactos no se mezclan aproximados: el orden elegido (precio, fecha…) y la paginación siguen siendo
fiables, y un filtro sin resultados no se rellena con otro producto. Se mantiene «vigentes antes que Sin oferta».

La regla de texto es dominio puro (`deals/domain/text_search.py`), el repositorio la traduce a SQL y
`deals/application/search_deals.py` decide cuándo corregir. El título normalizado vive en `deals.search_text`, columna que calcula PostgreSQL al guardar:
normalizar en cada consulta costaba más de 0,7 s con 5.000 fichas. Sin extensiones de PostgreSQL ni cambios de contrato. La migración se aplica antes que el código.

## Búsquedas sin resultado

- `deals` emite `SearchMissed` (ADR-023) y `analytics` lo guarda en `search_misses (search_date, query, times)`.
- **Cuándo:** `/deals/page`, página 1, sin filtros y sin resultados ni exactos ni corregidos. La web busca al pulsar Intro,
  no en cada tecla. La misma búsqueda repetida en 10 minutos cuenta una vez por proceso.
- **Qué:** texto normalizado, día y contador. Sin hora, IP, usuario, sesión ni navegador.
- **Se descarta:** correos, direcciones web, 7 o más cifras con cualquier separador (teléfonos, DNI, tarjetas), palabras de más de 25
  letras, más de 8 palabras o más de 80 caracteres. Un nombre propio no se puede detectar: por eso el plazo es corto.
- **Volumen:** 500 textos distintos al día. **Conservación:** 90 días, en la limpieza diaria de analítica (03:30).
- **Límite:** 60 búsquedas por texto al minuto por IP; los listados sin texto no cuentan.
- **Fallos:** tras enviar la respuesta, en otra sesión de BD, con límite de 3 s; se anotan en el log sin el texto.

## Pruebas

Unitarias de la regla de texto, del caso de uso y del filtro de privacidad. Integración en PostgreSQL real: búsquedas,
paginación, filtros, registro, límite, borrado, y migración arriba y abajo. Medición con 5.000 fichas.
