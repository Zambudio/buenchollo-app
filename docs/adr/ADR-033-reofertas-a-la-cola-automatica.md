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
- **Reglas**: las de los automáticos, con un mínimo del 10 % (el de lo manual), sin precio mínimo y sin filtro de marcas ni de tipo de producto. El dueño ya eligió ese producto.
- **Sin repetir en 10 días**, o en `AUTOPILOT_REPEAT_DAYS` si es mayor. La fecha que la revisión pone a la ficha al reactivarla no es una publicación: si
  contara, el chollo se bloquearía a sí mismo.
- **El plazo cuenta desde que salió**, no desde que se propuso. Los 7 días de la revisión solo valen ya para las alertas de usuarios.
- **Cuándo se cierra y cuándo vuelve** uno que está en la cola:

  | Qué ha pasado | Qué se hace |
  |---|---|
  | Él o una variante se ha publicado después de proponerse | Se cierra. Hace falta que vuelva a bajar o a estar en oferta |
  | Descarte pasajero (sin stock, precio, vendedor, textos, Telegram) | Vuelve cuando vence su plazo (12 horas o 7 días), si la revisión lo ve en oferta |
  | Lo quita el dueño de la cola, o termina la ficha | No vuelve solo. Si lo quitó, tampoco con otra bajada en 7 días |
  | Caduca con el automático parado | No reaparece al encender. Hace falta una bajada nueva |

- **Nada depende de una sola noche.** La revisión mira también las fichas en oferta que volvieron y ni se propusieron ni han salido: las que aún no
  cumplían los 10 días, las de una noche que se cortó y los «Programar de nuevo» cancelados que ya están a su precio.
- **Una entrega dudosa de Telegram** ([ADR-031](ADR-031-mensajero-telegram.md)) solo frena a los que vuelven si está dentro de su plazo de 10 días. Al resto la
  frena siempre, como antes.
- **Suman 40 puntos.** Con unos 150 candidatos en cola y 64 huecos al día, uno del 10 % caducaría sin salir.
- **La ficha se conserva**: título, textos, fotos, categoría, URL, votos y comentarios, con lo que el dueño corrija hasta el último momento. La revisión de
  madrugada ya pone al día el precio, el descuento y, si estaba sin oferta, la fecha, como antes de este cambio. Al salir se actualizan otra vez y se borra el cupón.
- **Un texto de la ficha que hable de precios, descuentos o cupones se cambia** por el que escribe la IA (`may_quote_old_price`, el mismo criterio que ya usan
  las programadas). Ante la duda, se cambia. El texto de Telegram es siempre nuevo.
- **La fecha de fin de la oferta de Amazon** sale en Telegram, pero no se guarda en la ficha: caducada por fecha, la revisión no la reactivaría nunca. La que
  haya puesto el dueño se conserva y sigue su regla. A cambio, la web puede enseñar la oferta hasta la revisión siguiente.
- **Un programado que no llega al 10 %** se aparca con motivo `low_discount`. Vuelve si llega al mínimo; si no, sigue en borrador y nunca pasa a «Sin oferta».

## Consecuencias

- Al canal Admin solo le llegan los avisos de fallo y, en modo prueba, las muestras.
- Con el automático apagado, los que vuelven esperan un día y caducan. No se avisa por otra vía.
- Uno que vuelve a estar en oferta pocos días después de publicarse sale al cumplir los 10 días, si sigue en oferta.
- La búsqueda conserva su plazo de 7 días: si encuentra el mismo producto con su 20 % o 15 %, puede sacarlo antes de los 10.
- Los chollos que publicó el propio sistema no entran por aquí: vuelven por la búsqueda, con su mínimo del 20 % o 15 %.
- Los avisos que Admin recibió antes de este cambio cuentan como publicados 10 días, porque el dueño los reenviaba a mano.
- Volver al código anterior exige deshacer antes la migración, que quita de la cola los que vuelven (guía).

---

<p align="center">
  <a href="../project/00-index.md">📘 Operativa</a> ·
  <a href="../guides/README.md">🔐 Guías</a> ·
  <a href="../../PROJECT_STATUS.md">🗒️ Bitácora</a>
</p>
