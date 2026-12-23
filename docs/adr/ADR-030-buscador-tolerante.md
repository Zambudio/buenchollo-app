# ADR-030: Buscador tolerante y registro de búsquedas sin resultado

- **Estado:** aceptada (2026-12-23)
- **Relacionadas:** [ADR-014](ADR-014-analitica-first-party-atribucion-sesiones.md), [ADR-023](ADR-023-bus-de-eventos-entre-modulos.md),
  [ADR-028](ADR-028-presupuesto-transferencia-supabase.md)
- **Diseño:** [`2026-12-22-buscador-tolerante-design.md`](../superpowers/specs/2026-12-22-buscador-tolerante-design.md)

## Contexto

El buscador comparaba el texto literal con el título (`ILIKE`). «airpods pro apple», «portatil» o «airpds» no daban nada
aunque el chollo existiera, y no quedaba constancia de lo que la gente busca y no hay.

## Opciones

1. **`pg_trgm` / `unaccent`.** La similitud por trigramas puntúa casi igual «S24» que «S25» y «8 GB» que «16 GB», justo lo que no se
   puede mezclar. Además, `unaccent` no está instalada.
2. **Búsqueda de texto completo de PostgreSQL.** No corrige erratas y parte mal modelos como `WH-1000XM5`.
3. **Motor externo** (Meilisearch, Typesense). Otro servicio que operar para un catálogo pequeño.
4. **Regla propia sobre una columna normalizada.**

## Decisión

Opción 4:

- `deals.search_text`: título y marca normalizados, **calculada por PostgreSQL** al guardar. Normalizar en cada consulta
  tardaba más de 0,7 s con 5.000 fichas; con la columna, unos 25 ms.
- Deben estar todas las palabras, en cualquier orden. Números y modelos, exactos (`deals/domain/text_search.py`).
- Las erratas se corrigen **solo si el catálogo visible no tiene ninguna coincidencia exacta**, con palabras que sí
  existen en él. Así no se mezclan resultados aproximados con exactos, ni cambian el orden elegido y la paginación.
- `deals` emite `SearchMissed` y `analytics` guarda en `search_misses` texto, día y contador, sin identificadores.
  Se descartan correos, webs y textos con 7 o más cifras, también codificados o con otros separadores. 500 textos nuevos
  al día y 90 días de conservación; sus datos no entran en la copia de seguridad, que los guardaría más tiempo.
- **Uso abusivo:** 60 búsquedas por texto al minuto por IP y proceso, sumando `/deals` y `/deals/page`. Los listados sin
  texto no cuentan, porque los pide el servidor de la web y puede compartir IP. Con más de 3 palabras desconocidas no se corrige.
- **Conexiones:** `/deals/page` devuelve la suya antes de registrar (`Depends(get_db, scope="function")`). Si no, con el pool
  lleno (3+2) cada petición esperaría a una segunda conexión. No se aplica al repositorio común: las rutas que además
  piden `get_db` abrirían dos sesiones.

## Consecuencias

- Si cambia `normalize` (`core/text.py`) hace falta una migración que recalcule la columna; un test lo avisa.
- **Orden de despliegue:** la migración va antes que el código nuevo, porque crear un chollo ya lee `search_text`.
- Una corrección puede llevar a otro producto de nombre casi igual: «steam deck» enseña un «Stream Deck» si no hay ninguna
  Steam Deck, y esa búsqueda no cuenta como demanda.
- Un nombre propio escrito en el buscador no se puede detectar: se borra a los 90 días.
- Un anónimo puede agotar los 500 textos de un día; la tabla queda acotada, pero ese día no se apunta nada nuevo.
- Algunas búsquedas normales no cuentan como demanda porque suman 7 cifras («rtx 4070 1440p», «1920x1080 144hz»). Es el
  lado prudente: la búsqueda funciona igual.
- El contador es orientativo: no cuenta quién busca y agrupa repeticiones de 10 minutos en cada proceso de la API (hay 2).

Consultar la demanda (solo lectura):

```sql
SELECT query, sum(times) AS veces, max(search_date) AS ultima
FROM search_misses
WHERE search_date >= current_date - 30
GROUP BY query ORDER BY veces DESC LIMIT 50;
```
