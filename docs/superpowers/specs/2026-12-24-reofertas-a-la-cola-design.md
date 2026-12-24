# Los chollos que vuelven, a la cola automática — diseño

- **Fecha**: 2026-12-24 · **Encargo del dueño**, del mismo día
- **Rama**: `Zambudio/reofertas-a-la-cola`, desde `develop` (`aa1eb84`, con la #236 dentro)
- **Decisión**: [ADR-033](../../adr/ADR-033-reofertas-a-la-cola-automatica.md). Cómo funciona: [`PUBLICACION-AUTOMATICA.md`](../../guides/PUBLICACION-AUTOMATICA.md)

**[V]** es un dato comprobado en el código o con consultas de solo lectura en producción (2026-12-24).

## 1. Qué cambia

La revisión diaria encuentra chollos que vuelven a estar en oferta o bajan de precio y manda a Admin un aviso y una copia para reenviar. Desde ahora
los propone a la cola automática, que los comprueba otra vez en Amazon y los publica en el canal principal, la web y las redes.

## 2. Supuestos del encargo, comprobados

| Supuesto | Resultado |
|---|---|
| Los publicados que vuelven a bajar llegan a Admin | **[V]** Sí: `reactivated` y `price_dropped`, si hace 10 días o más que salieron |
| Los programados que no salieron por precio llegan a Admin | **[V]** A medias. El borrador que vuelve a su precio, sí (`draft_activated`). Lo más común es otro camino: entra en la web como «Sin oferta» y se reactiva después; ya llegaba, pero como si se hubiera publicado (63 fichas así) |
| … y los cancelados por no llegar al 10 % | **[V] No.** Desde la #232 vuelven a borrador normal y la revisión no los mira. Hay que incluirlos (§ 4) |
| Ya están en la web | **[V]** Sí. La revisión reactiva la ficha de madrugada, antes de que salga nada en Telegram. Se conserva |
| Si nunca tuvo ficha, se crea | **[V]** No se da: toda programación tiene ficha, aunque sea en borrador (845 de 845). Se publica esa misma |
| Los que publicó solo el sistema | **[V]** Nunca llegaban a Admin y siguen igual: vuelven por la búsqueda, con su mínimo del 20 % o 15 % |
| La cola los publicará durante el día | **[V] No sin ayuda.** Hay 156 candidatos vigentes, puntuación media 42, y caben 64 al día. Uno del 10 % puntúa unos 15: caducaría sin salir (§ 3.4) |
| El plazo de la revisión | **[V]** 10 días desde la última publicación; la cola usa 7. Gana 10 |

Ninguno contradice el encargo.

## 3. Piezas

1. **Revisión** (`catalog/application/reactivation_notifier.py`): deja de escribir en Telegram. Sigue disparando las alertas de usuarios y entrega cada
   vuelta a un puerto, `ReturnQueue`; lo pone `deal_autopilot` en la composición. Lo mismo con «Ejecutar ahora» del panel.
2. **Entrada** (`deal_autopilot/application/returns.py`): comprueba plazo, programación del dueño y reglas de precio, y da de alta el candidato.
3. **Cola** (`autopilot_candidates`): la misma tabla, el mismo ritmo y la misma elección. Los que vuelven llevan `origin`, su `deal_id`, cuándo entraron y
   cuándo se publicaron por última vez.
4. **Orden**: el dueño ya los eligió una vez, así que suman puntos para quedar en la parte alta, sin saltarse la variedad. Mientras la revisión
   confirme que siguen en oferta, se renuevan cada noche (14 días como mucho), como los demás cuando la búsqueda los vuelve a ver. Con el automático apagado no se renuevan.
   Cuándo se cierran, vuelven o caducan: tabla de la [ADR-033](../../adr/ADR-033-reofertas-a-la-cola-automatica.md).
5. **Preparación** (`prepare.py`): otra consulta a Amazon, con mínimo del 10 % (el que se enseña, como en lo manual), máximo del 50 %, inflados fuera, sin
   precio mínimo, nuevo y a no más de un 10 % por encima del precio con el que entró, siempre por debajo del de la última publicación. Texto de Telegram nuevo, con las mismas comprobaciones que los
   demás: el antiguo puede hablar de fechas, cupones o precios pasados. Título, descripción, fotos y categoría, los de la ficha.
6. **Publicación** (`policy.py` y el worker de siempre): última consulta a Amazon con esas mismas reglas.
7. **Panel**: de dónde viene cada candidato y cuándo se publicó por última vez.

**Migración** `20261224120000`: cinco columnas en `autopilot_candidates` (`origin`, `deal_id`, `proposed_at`, `last_published_at`, `max_price`), nulas o con valor por
defecto.

## 4. Programado que no sale por no llegar al 10 %

Se aparca con motivo `low_discount`. La revisión solo lo publica si vuelve a llegar al 10 %. Si no, sigue en borrador: nunca pasa a «Sin oferta», que es lo
que evitaba la #232.

## 5. Sin duplicados

- **Ficha**: el candidato guarda su `deal_id`. Al salir se actualiza esa fila, así que conserva URL, votos y comentarios. Hasta entonces no se toca.
- **Cola**: una fila por ASIN, como hasta ahora. Si la búsqueda ya lo tenía, la fila pasa a ser la de la vuelta; si está reservado para salir, no se toca.
  La búsqueda no pisa ni descarta uno que vuelve.
- **No repetir**: ni publicado en cualquier canal, ni programado, ni enseñado en la prueba, él o una variante, en 10 días. La reactivación de madrugada pone
  fecha de hoy a la ficha y no cuenta como publicación; si contara, se bloquearía a sí mismo.
- **Envío**: el mismo de los automáticos (turno único, reserva previa, `telegram_relays` y 24 h por red). Las publicaciones antiguas de la ficha no estorban.

## 6. Transición

- **Lo que ya está en Admin** se queda ahí. El dueño lo reenvía a mano y la aplicación no se entera, así que esos avisos (33 en 10 días) cuentan como
  publicación durante 10 días: no se repite lo que ya haya reenviado.
- **Borradores aparcados** (7 por stock): entran cuando vuelvan. No hay que tocar datos.
- Lo que pase entre el despliegue y la siguiente revisión (de madrugada) no cambia nada.

## 7. Riesgos

- **Más peso de lo que vuelve**: de 3 a 10 al día. No desplaza a lo demás más que eso.
- **Un producto que solo baja del 10 al 15 %** nunca es «inflado»: su propio precio ya está a menos del 15 % de la referencia. Sale como «PVP recomendado».
- **Vuelta atrás**: hay que deshacer antes la migración, que quita de la cola los que vuelven (guía).
