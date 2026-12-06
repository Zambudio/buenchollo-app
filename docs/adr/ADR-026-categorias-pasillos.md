# ADR-026: Categorías en «pasillos», portada persistente y retirada de los tops

- **Estado:** aceptada (2026-12-06)
- **Sustituye a:** [ADR-018](ADR-018-tops-comunitarios-productos.md) (tops comunitarios con votos de producto)
- **Relacionadas:** [ADR-002](ADR-002-migracion-baas-a-api-gateway.md) (API Gateway; Storage directo desde el panel),
  [ADR-012](ADR-012-motor-tareas-programadas.md) (scheduler), [ADR-015](ADR-015-ingesta-imagenes-backend.md)
  (Pillow → WebP → Storage)

## Contexto

Los tops por categoría (ADR-018) no arrancaron: con la comunidad empezando casi todos los productos estaban a 0 votos
y el podio no aportaba. Las páginas de categoría eran una lista de enlaces sin fotos ni datos, y `/categorias`
pedía las 50 últimas ofertas solo para sacar una foto por categoría. Pedro eligió la propuesta C · «Pasillos» del
estudio de diseño: cada categoría es un pasillo con su escaparate (las fotos de sus mejores chollos en abanico), la
pegatina del mayor descuento y la estantería de subcategorías.

## Decisión

1. **Se retiran los tops**: tabla `product_top_votes`, endpoints `/v1/catalog/tops/{slug}`, `/v1/catalog/my-votes`
   y `/v1/catalog/products/{id}/vote` (ahora 404), servicios, tests y la UI (podio, «Votar producto» en la ficha).
   No había URLs públicas propias de los tops: vivían dentro de `/categoria/{slug}`, que sigue existiendo, así que no
   hacen falta redirecciones 301. El menú «Tops y categorías» pasa a «Categorías».
2. **Resumen agregado** `GET /v1/categories/overview` (público, caché `s-maxage=30`): por cada categoría activa,
   número de chollos activos, mayor descuento, sus 3 mejores chollos (por descuento) con foto, precio y tienda, la
   intro y la portada. Una consulta por dato (no N+1); las tres vistas se pintan con él. La web ordena los pasillos
   y sus subcategorías por chollos activos (más primero; a igualdad, alfabético en español), así que las vacías
   quedan al final; `display_order` ya no decide el orden en `/categorias` ni en `/categoria/$slug` (2026-12-06).
   El menú lateral usa el mismo resumen y el mismo orden (solo las principales con chollos); para ello el
   overview incluye también el `icon` de cada categoría (TD-71, 2026-12-06).
3. **Portada persistente** en `categories.cover_image_url` / `cover_source` (`deal`, `amazon` o `manual`) /
   `cover_updated_at`:
   - El job `refresh_category_covers` (cada hora, minuto 23, en el scheduler) pone la foto del mejor chollo activo; sin
     activos **se conserva** la guardada; si nunca tuvo, la del último chollo de su historial.
   - Las que siguen sin foto buscan un producto en Amazon (Creators API `searchItems`, 1 búsqueda/s por el límite de
     1 TPS), descargan la imagen solo de las CDN de Amazon, la convierten a WebP y la suben a
     `deal-images/categories/`.
   - Desde el panel se fija a mano (URL https o imagen subida a Storage) y **gana siempre** hasta que se vuelve a
     «automática»: el refresco no la toca aunque haya chollos activos, el resumen la devuelve como portada
     (`cover_is_manual: true`) y la web la pone delante del abanico de chollos.
   - El refresco guarda con `set_auto_cover`, un `UPDATE` condicionado a que la portada no sea manual, así que tampoco
     pisa una manual fijada desde el panel mientras el refresco estaba en marcha.
   - El resumen muestra en vivo la foto del mejor chollo activo salvo portada manual; la web aún resuelve una cadena de
     respaldo (la suya → la del padre → la de su primera subcategoría) para que ninguna quede sin imagen.
4. **Intro SEO editable** en `categories.description`: la migración da una propia a las 91 categorías y
   subcategorías (solo donde estaba vacía) y el panel la edita. La web usa la de la API y, si falta, una plantilla.
5. **SEO de las vistas**: H1 «Chollos de X», title con el número de ofertas, meta description ≤ 158, canonical, migas
   visibles + `BreadcrumbList`, y `CollectionPage` con su `ItemList` (chollos o categorías) en el head SSR. Las
   categorías sin chollos activos son `noindex` y salen del sitemap.

## Consecuencias

- Migración `20261206120000`: borra `product_top_votes` (los votos se pierden; el `downgrade` recrea la tabla vacía),
  añade las columnas de portada, rellena portadas desde el historial de chollos y las intros. **Backup de
  `product_top_votes` antes de desplegar** (`pg_dump --data-only -t public.product_top_votes`), además del `pg_dump`
  habitual.
- `/categorias` hace 1 llamada a la API en lugar de 2, y la página de categoría 2 en lugar de 4.
- Las fuentes de texto se precargan y tienen un respaldo con sus métricas (`size-adjust`), lo que quita el salto de
  diseño al cargar la fuente en toda la web.
- El job de portadas necesita las credenciales de Amazon y la `service_role key` de Supabase que ya usa la API; sin
  Amazon, las categorías sin historial quedan en `still_missing` (la web usa el respaldo).
