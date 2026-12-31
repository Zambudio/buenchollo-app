# ADR-029: Publicación automática de chollos

- **Estado:** aceptada (2026-12-22)
- **Relacionadas:** [ADR-001](ADR-001-monolito-modular-fastapi.md), [ADR-023](ADR-023-bus-de-eventos-entre-modulos.md),
  [ADR-024](ADR-024-publicacion-canal-whatsapp.md), [ADR-028](ADR-028-presupuesto-transferencia-supabase.md)
- **Guía:** [`PUBLICACION-AUTOMATICA.md`](../guides/PUBLICACION-AUTOMATICA.md) · **Diseño:**
  [`2026-12-22-publicacion-automatica-chollos-design.md`](../superpowers/specs/2026-12-22-publicacion-automatica-chollos-design.md)

## Contexto

Los chollos se buscan y programan a mano. Se quiere que el sistema los busque, filtre, redacte y publique solo entre las
8:00 y las 24:00, sin tocar lo que se programa a mano, sin repetir producto en 7 días y sin agotar la cuota
de Amazon.

## Opciones

1. **Que Chollorreria publique también aquí.** Una sola búsqueda, pero acopla dos proyectos y dos bases de datos.
2. **Rellenar el calendario con días de antelación.** Casi sin piezas nuevas, pero con precios viejos y huecos que mover.
3. **Cola propia y programación al momento.**

## Decisión

Opción 3, en el módulo `deal_autopilot`:

- Cada 30 min se buscan candidatos en Amazon y los que pasan todos los filtros entran en una cola.
- Cada 5 min se decide si toca publicar. Si toca, se vuelve a comprobar el mejor candidato en Amazon, la IA redacta el
  texto y se crea una fila normal en `scheduled_deals` con `origin='auto'` para unos minutos después.
- Publica el worker de siempre: la tarjeta, la web y las redes son el mismo código que usa lo manual.
- El modo (apagado, prueba o en marcha) vive en la base de datos. Sin fila, o si no se puede leer, es **apagado**.
- La prueba escribe en el canal Admin sin pasar por el worker ni emitir el evento: no puede llegar a la web ni a las redes.
- La tarjeta se prepara primero y la reserva se confirma **antes** de enviar. Ante una caída a mitad de envío se prefiere
  perder un mensaje a repetirlo; una caída anterior se recupera sola.
- La prueba y en marcha comparten el código que elige, para que lo que se valida sea lo que saldrá (2026-12-23).
- El precio recomendado de Amazon se rotula «PVP recomendado» y no «antes», salvo que conste que se cobró; las referencias que nuestro
  historial desmiente se descartan (2026-12-23). El tipo va en `deals.price_reference_type`, que ya existía: sin migración.
- Las muestras de la prueba cuentan como publicadas 7 días, porque el dueño las pasa a mano al canal principal (2026-12-23).
- Como mucho uno de la misma marca y tipo de producto cada 24 h, contando lo manual. El tipo es la subcategoría de la web: no pide
  datos nuevos a Amazon ni a la IA. Se prefiere esperar a relajarla.
- Dos seguidos del mismo tipo se evitan aunque sean de otra marca, mirando también la manual siguiente (2026-12-23). Es una
  preferencia del orden, no un filtro: sin alternativa sale igual.
- Una automática guarda aparte lo que va a cambiar (`scheduled_deals.auto_data`): la ficha existente no se toca hasta que el
  envío sale.
- Los chollos del dueño que vuelven a estar en oferta entran en la misma cola, con un mínimo del 10 % (2026-12-24,
  [ADR-033](ADR-033-reofertas-a-la-cola-automatica.md)).
- Lo manual y lo automático comparten un bloqueo de Postgres al programar. Si chocan, gana lo manual.

## Consecuencias

- Dos jobs, tres tablas y un panel (`/admin/automatico`) más. Sin dependencias nuevas ni cambios de `.env` obligatorios.
- Hasta 600 llamadas al día a Amazon. Ante un 429, lo automático se para primero.
- La reserva previa también protege lo manual (cierra TD-56).
- Sin buenos chollos no se publica: la cantidad diaria no está garantizada. La regla de casi iguales la reduce más.
- Los chollos automáticos se comprueban a diario como los demás, sin límite de antigüedad (corregido el 2026-12-31). Antes salían de la revisión a los
  30 días de **publicarse**, porque se creía que cada uno gastaba una petición: van de 10 en 10. Si Amazon limita las peticiones, la revisión espera y,
  si insiste, deja el resto para otra noche; no usa el tope de 600 de este módulo. Cuándo revisarlo:
  [TD-124](../project/10-technical-debt.md).
