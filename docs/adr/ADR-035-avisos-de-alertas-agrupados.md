# ADR-035: Tres avisos de alertas al día y el resto, agrupado

- **Estado:** aceptada (2026-12-24)
- **Relacionadas:** [ADR-034](ADR-034-programados-con-precio-real.md), [ADR-023](ADR-023-bus-de-eventos-entre-modulos.md)

## Contexto

Desde [ADR-034](ADR-034-programados-con-precio-real.md) también avisa en la web lo programado y lo automático. Una alerta amplia genera un aviso por
publicación. El dueño quiere que no lleguen tantos.

## Decisión

- **Como mucho 3 avisos sueltos de alertas por persona y día** (día natural de Madrid), venga de donde venga la publicación.
- **Del cuarto en adelante, un único aviso agrupado por persona y día**, que se va actualizando: «N chollos más de tus alertas». Lleva a
  `/notificaciones/<id>`, con esos chollos, el más reciente primero. Solo los ve su dueño, y no salen los que ya no son públicos.
- **Al actualizarse no vuelve a constar como no leído.** Avisa una vez, al crearse. Si volviera a marcarse, quien lo lee recibiría otro aviso por cada
  chollo, justo lo que se quiere evitar. Lo máximo son 4 avisos sin leer por persona y día.
- Los demás tipos de aviso y el resumen nocturno por correo siguen igual.

### Cómo se guarda

El agrupado es un aviso de tipo `alert_group`. Cada chollo que entra en él conserva su propia fila `alert_match`, con su `deal_id`, ya leída y con
`notifications.group_id` apuntando al agrupado. La lista no enseña las filas que tienen `group_id`.

Así, «una vez por persona y chollo» se sigue decidiendo con `notifications.deal_id`, y el número N y la página salen de contar esas filas.

### Dos procesos a la vez

Avisar pide un turno único (`pg_advisory_xact_lock`) hasta el fin de la transacción, y el tope se mira después de tenerlo. Sustituye al bloqueo de la fila
del chollo de ADR-034, que no servía entre chollos distintos. Quien tiene el turno no debe tocar filas de otros chollos: podría haber un interbloqueo.
Por eso la revisión diaria trata primero la cola y avisa al final. Si aun así se cruzara con una edición del mismo chollo, PostgreSQL lo resuelve en un
segundo y solo se pierde un aviso.

### Si falla

El cruce va en un punto de guardado y no lanza: se pierde el aviso, no la publicación. Antes, en lo publicado a mano, un error al avisar la deshacía.
El turno se espera como mucho 10 segundos: si no llega, también se pierde solo el aviso.

## Alternativas descartadas

- **Un contador o una lista de chollos dentro del agrupado**: habría dos sitios donde mirar si ya se avisó de un chollo.
- **Agrupar solo al mostrar**, sin tocar la base: el contador de no leídos y el tope se calcularían en cada visita.
- **Un turno por persona**: con varias personas por chollo hay que pedirlos en orden, y las publicaciones son pocas.

## Consecuencias

- Migración `20261224210000`: una columna nula y su índice en `notifications`. El código anterior funciona con ella puesta y no se modifica ningún aviso que
  ya exista. Los de hoy cuentan para el tope.
- **Vuelta atrás**: hay que deshacer la migración antes de cambiar el código, porque la API no arranca con una revisión que no conoce
  ([despliegue](../project/08-deployment.md#-rollback)). Los chollos agrupados se quedan como avisos ya leídos, así que no se vuelve a avisar de ellos.
- Al desplegar, hasta que se reinicia el planificador, el código anterior puede mandar algún suelto por encima de 3.
- Si un chollo del agrupado se borra, N se corrige cuando entra otro. Si pasa a borrador, sigue contando en N aunque la página no lo enseñe.
- Si se borra un chollo del que ya se avisó, deja de contar para el tope de ese día.
- Un aviso agrupado ya leído sigue creciendo sin que nada lo indique: está en la lista de notificaciones.

---

<p align="center">
  <a href="../project/00-index.md">📘 Operativa</a> ·
  <a href="../guides/README.md">🔐 Guías</a> ·
  <a href="../../PROJECT_STATUS.md">🗒️ Bitácora</a>
</p>
