# ADR-033: Los chollos que vuelven salen por la cola automática

- **Estado:** aceptada (2026-12-24)
- **Relacionadas:** [ADR-017](ADR-017-catalogo-permanente.md) (cambia sus puntos 4 y 8), [ADR-023](ADR-023-bus-de-eventos-entre-modulos.md),
  [ADR-029](ADR-029-publicacion-automatica-chollos.md)
- **Guía:** [`PUBLICACION-AUTOMATICA.md`](../guides/PUBLICACION-AUTOMATICA.md#chollos-que-vuelven) · **Diseño:**
  [`2026-12-24-reofertas-a-la-cola-design.md`](../superpowers/specs/2026-12-24-reofertas-a-la-cola-design.md)

## Contexto

La revisión diaria encuentra chollos del dueño que vuelven a estar en oferta o bajan más, y borradores de programaciones que no salieron.
Los mandaba al canal Admin para reenviarlos a mano. Desde que hay publicación automática, ese paso sobra.

## Opciones

1. **Publicarlos en el momento, de madrugada.** Es otro camino de envío, sin ritmo ni la última consulta a Amazon.
2. **Una cola aparte.** Habría que repartir los huecos entre dos colas y repetir las reglas de variedad.
3. **La misma cola, con el origen apuntado.**

## Decisión

Opción 3.

- `ReactivationNotifier` ya no escribe en Telegram: propone cada chollo a un puerto, `ReturnQueue`. Lo atiende `deal_autopilot`, que se monta en
  `scheduled_tasks/application/factory.py`. Las alertas de usuarios no cambian.
- `autopilot_candidates` gana `origin` (`search`, `returned` o `unsent`), `deal_id`, `proposed_at` y `last_published_at`.
- **Reglas**: las de los automáticos, con un mínimo del 10 % (el de lo manual) y sin filtro de marcas ni de tipo de producto. El dueño ya eligió ese producto.
- **Sin repetir en 10 días**, o en `AUTOPILOT_REPEAT_DAYS` si es mayor. La fecha que la revisión pone a la ficha al reactivarla no es una publicación: si
  contara, el chollo se bloquearía a sí mismo.
- **Suman 40 puntos.** Con unos 150 candidatos en cola y 64 huecos al día, uno del 10 % caducaría sin salir.
- **La ficha se conserva**: título, textos, fotos, categoría, URL, votos y comentarios. Cambian el precio, el descuento y la fecha, y solo cuando ha salido.
  El texto de Telegram es nuevo, porque el antiguo puede hablar de precios o fechas pasados.
- **Un programado que no llega al 10 %** se aparca con motivo `low_discount`. Vuelve si llega al mínimo; si no, sigue en borrador y nunca pasa a «Sin oferta».

## Consecuencias

- Al canal Admin solo le llegan los avisos de fallo y, en modo prueba, las muestras.
- Con el automático apagado, los que vuelven esperan un día y caducan. No se avisa por otra vía.
- Los chollos que publicó el propio sistema no entran por aquí: vuelven por la búsqueda, con su mínimo del 20 % o 15 %.
- Los avisos que Admin recibió antes de este cambio cuentan como publicados 10 días, porque el dueño los reenviaba a mano.
- Volver al código anterior exige deshacer antes la migración, que quita de la cola los que vuelven (guía).

---

<p align="center">
  <a href="../project/00-index.md">📘 Operativa</a> ·
  <a href="../guides/README.md">🔐 Guías</a> ·
  <a href="../../PROJECT_STATUS.md">🗒️ Bitácora</a>
</p>
