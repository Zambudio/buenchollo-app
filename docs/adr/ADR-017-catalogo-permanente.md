# ADR-017 — Catálogo permanente: los chollos ya no se borran

## Estado

**Aceptado** · 2026-11-06 · Fase 1 implementada y desplegada en producción. Sustituye la parte de
ADR-012 que borraba chollos y el punto de ADR-016 «aprobar borra los expirados».

## Contexto

Hasta ahora un chollo se borraba cuando caducaba (job de las 03:00 y al arrancar el
scheduler) o cuando la revisión de precios detectaba subida, falta de stock o fin de la
rebaja. Con él desaparecían la URL (y su posicionamiento), los votos, los comentarios y los
favoritos (borrado en cascada). La visión del proyecto (04/11/2026) es pasar a un catálogo
permanente y multitienda, con la sección de chollos y Telegram como capa rápida encima.

## Decisión

1. **Separar producto, tienda y oferta sin rehacer `deals`.** Nuevo módulo `catalog` con
   `products` (ficha permanente) y `product_listings` (el producto en una tienda: precio
   vigente, referencia, stock, disponibilidad, `unavailable_since`, `last_checked_at`).
   `deals` sigue siendo la oferta y la página pública (`/chollo/:slug`) y gana
   `product_id`, `listing_id`, `offer_end_reason`, `offer_price` (precio con el que se
   publicó o reactivó), `last_price_check_at` y el antispam del canal Admin. Un deal por
   listing: la reactivación reutiliza el mismo deal (misma URL, votos y comentarios).
   Migración `20261105120000`, reversible, con backfill que agrupa por tienda + ASIN.
2. **Ciclo de vida por estado, no por borrado.** `active` = en oferta; `expired` = sin
   oferta ahora, ficha visible y fuera de listados. La tarea `price_check` pasa a diaria y
   revisa listings: actualiza precio/stock, termina ofertas (`price_increase`,
   `no_longer_deal`, `out_of_stock`, `not_found`) y las reactiva. Reglas puras en
   `catalog/domain/offer_rules.py`.
3. **Reactivación con histéresis según el motivo de fin**: subida → solo si vuelve a su
   `offer_price`; agotado/retirado → si vuelve con stock dentro de la tolerancia; ya no
   rebajado → si la tienda vuelve a marcar descuento ≥ `min_discount_percent` dentro de la
   tolerancia. Nunca se reactiva algo que la misma revisión terminaría. El descuento que
   informa Amazon es frente a su propia referencia y, por sí solo, no prueba una bajada.
   *Cambiado el 2026-12-23:* `min_discount_percent` ya no existe. Ninguna oferta vuelve a la
   web por debajo del 10 % (`MIN_DISCOUNT`, `app/core/discount.py`), el mismo mínimo que al
   publicar a mano, sea cual sea el motivo de fin.
4. **Aviso al canal Admin** (nunca al oficial) tras el commit de cada ejecución, como mucho
   uno por deal cada 7 días salvo que el precio baje más; las alertas de usuario se
   disparan con el mismo antispam. La web reactiva sin aprobación. *Ampliado el
   2026-11-06:* también avisa de las bajadas de precio de ofertas activas
   (`price_drop_percent`) y el aviso va seguido de la última publicación de Telegram del
   chollo (tabla `telegram_publications`) con el precio corregido, lista para reenviar.
   *Ampliado el 2026-11-18:* el canal Admin solo recibe el aviso si el chollo se publicó
   hace al menos 10 días (`REPOST_MIN_AGE`): cuenta la última publicación registrada en
   Telegram en cualquier canal (se publica en el canal Admin y desde allí se reenvía al
   oficial; los avisos de esta revisión no se registran) o, si nunca se publicó allí,
   el alta en la web (`created_at`; no
   `published_at`, que la reactivación pone a la fecha actual). El aviso indica esa fecha.
   Las alertas de usuario no dependen de esa antigüedad.
   *Cambiado el 2026-12-24 ([ADR-033](ADR-033-reofertas-a-la-cola-automatica.md)):* ya no se escribe a Admin. El chollo entra en la
   cola de publicación automática, con los mismos 10 días. El antispam de 7 días queda solo para las alertas de usuario.
5. **Única eliminación automática:** un listing con disponibilidad confirmada como
   `unavailable`/`not_found` durante `purge_after_days` (30). Si al producto le quedan otras
   tiendas solo se quita esa; si no, se eliminan producto y deals. Un fallo de Amazon nunca
   cuenta como «no disponible». *Aclarado el 2026-12-24:* el plazo empieza de nuevo cuando el chollo vuelve a
   ofrecerse. Antes contaba desde la vez anterior que se agotó y una ficha recién republicada se podía borrar.
6. **Amazon:** solo se guarda el precio vigente, sobrescrito en cada revisión; ningún
   histórico. *Sustituido el 2026-11-20 por [ADR-020](ADR-020-historico-de-precios.md):
   ahora hay histórico propio en `price_history`.* La ficha solo presenta un precio como actual si tiene ≤ 24 h. Peticiones
   espaciadas (~1/s, la Creators API responde 429 si se excede), un reintento por lote y
   solo identificadores con formato ASIN (uno inválido hace que Amazon rechace el lote).
7. **Alta de un producto conocido:** panel, propuesta aprobada o chollo programado
   reactivan el deal `expired` existente en vez de crear otro o borrarlo.
   *Ampliado el 2026-12-04 (PR #136):* al autorrellenar desde un enlace, un ASIN en
   borrador o «Sin oferta» se reaprovecha igual (mismo registro, datos nuevos y
   `created_by` del admin que lo reprograma). Uno programado no admite otra programación
   (`DealAlreadyScheduled`, 409, con bloqueo `SELECT ... FOR UPDATE` del chollo y la
   única `scheduled_deals_deal_id_key` como red de seguridad). Uno publicado solo se
   reprograma a petición («Programar de nuevo»): sigue activo en la web con los datos
   nuevos, la programación solo lo relanza a las redes y cancelarla no lo despublica.
8. *Ampliado el 2026-12-03:* **borradores aparcados.** Cuando el worker de
   programaciones cancela una publicación (precio > +10 % o sin stock/oferta), el chollo
   vuelve a `draft` con `deals.parked_reason` (`price_increase` / `out_of_stock`;
   migración `20261203120000`, con backfill de los cancelados anteriores). `get_checkable`
   los incluye cuando el listing no tiene oferta pública y `price_check` los publica con las
   reglas de `catalog/domain/parked_drafts.py` (las mismas de reactivación, tomando el
   motivo de aparcado como motivo de fin): vuelve a cumplirlas → `active`
   (`draft_activated`), disponible sin cumplirlas → `expired` (`draft_no_offer`,
   conserva `offer_price` como referencia), sin stock o sin precio → sigue en borrador
   con el precio al día. Solo con la ficha completa (título, slug, enlace, categoría,
   ASIN e imagen). Una fecha de fin o un cupón ya vencidos se limpian al publicar. Un
   cambio de estado manual quita `parked_reason`: lo decidido a mano no se publica solo.
   `draft_activated` avisa al canal Admin (nunca al oficial) en la misma ejecución de
   madrugada, con su borrador de Telegram con el precio corregido; la regla de 10 días
   solo se aplica si ya tenía una publicación registrada en Telegram.
   *Cambiado el 2026-12-24 ([ADR-033](ADR-033-reofertas-a-la-cola-automatica.md)):* en vez del aviso, entra en la cola automática. Se
   añade el motivo `low_discount` (no llegaba al 10 %): se activa si llega; si no, sigue en borrador y nunca pasa a `expired`.
9. *Ampliado el 2026-12-03:* **las fichas «Sin oferta» se encuentran.** `GET /v1/deals`
   y `/v1/deals/page` aceptan `include_expired` (solo con `search` y sin
   `min_discount`): devuelven también los `expired`, siempre detrás de los activos y con
   `status` y `last_price_check_at` en la tarjeta. `/explorar?q=` lo usa y las muestra en
   una sección propia «Sin oferta ahora»; la ficha muestra el último precio comprobado
   como «Precio actual · sin oferta» con su fecha (Amazon: solo si tiene ≤ 24 h).
   *Cambiado el 2026-12-31 ([ADR-036](ADR-036-sin-oferta-como-catalogo.md)):* salen también sin texto y en las categorías, en la misma lista y con el
   aspecto normal; y las que terminaron por una fecha de Amazon también vuelven.

## Consecuencias

- Las URLs de chollos son permanentes; el sitemap incluye también los `expired`.
- El botón y el endpoint «Restaurar» desaparecen; `scheduled_task_run_items` registra
  transiciones (`offer_ended`, `reactivated`, `purged`). Las columnas `restored_*` quedan
  sin uso para no tocar el histórico.
- Coste de Amazon: una petición por cada 10 productos y día (≈ 1 s cada una). Con miles de
  productos hará falta priorizar la cadencia (Fase 3) y sacar la ejecución manual del
  ciclo petición/respuesta HTTP (TD-41).
- `downgrade` de la migración desactiva `price_check`: el código anterior borraba lo que
  revisaba.
- Exclusión mutua entre el worker y «Ejecutar ahora» con una marca atómica
  (`scheduled_tasks.running_since`, caduca a los 30 min) en lugar de un advisory lock: la
  transacción se cierra antes de consultar Amazon para no retener conexiones de PgBouncer.
- Solo es «no encontrado» lo que Amazon declara inexistente en `errors`; una respuesta vacía
  sin errores por producto es un fallo del lote. Reactivar limpia los datos de la oferta
  anterior (fecha de fin, cupón, precio «antes») y nunca se reactiva una oferta cuya fecha de
  fin ya pasó. Los productos sin ningún chollo se eliminan en la revisión diaria.

## Alternativas descartadas

- **Renombrar `deals` a `offers` y crear una ficha `/producto/:slug` ya.** Rompía API,
  frontend, FKs y tests sin beneficio inmediato; la ficha multitienda llega en Fase 2.
- **Un deal nuevo por cada periodo de oferta.** Perdía votos/comentarios y la URL posicionada
  en cada reactivación.
- **Reactivar por el descuento que informa la tienda.** Probado con datos reales: convertía
  subidas de precio en «vuelve a estar en oferta» (spec 5.2 corregido).
