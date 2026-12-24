# ADR-034: Lo programado sale con el precio real y avisa en la web

- **Estado:** aceptada (2026-12-24)
- **Relacionadas:** [ADR-023](ADR-023-bus-de-eventos-entre-modulos.md), [ADR-024](ADR-024-publicacion-canal-whatsapp.md),
  [ADR-029](ADR-029-publicacion-automatica-chollos.md), [ADR-033](ADR-033-reofertas-a-la-cola-automatica.md)

## Contexto

Tres decisiones del dueño del 2026-12-24:

1. Una programación con la web pendiente salía con el precio guardado aunque Amazon tuviera otro, hasta un 10 % más caro.
2. Lo programado y lo automático no avisaba en la web a quien tenía una alerta que coincidía. Lo publicado a mano, sí.
3. La cola de WhatsApp no descartaba lo atrasado ni dejaba repetir un chollo a propósito, a diferencia de Instagram y Facebook.

## Decisión

### 1. El precio

- A la hora de salir se consulta Amazon siempre, también con la web pendiente. Las reglas no cambian: con stock, como mucho un 10 % más caro que al
  programarlo y un 10 % de descuento. Si las cumple, sale con el precio, el descuento, el ahorro y la tarjeta de ese momento, y con ellos se actualiza la ficha.
- Si no las cumple, no sale y sigue el camino de [ADR-033](ADR-033-reofertas-a-la-cola-automatica.md).
- La comprobación de cinco minutos antes solo cancela: no cambia el precio de partida, para que dos subidas seguidas no pasen el límite.
- **Si Amazon no responde, no sale.** Se reintenta cada 5 minutos durante 30 y después queda en error, con su motivo.
- **Sin ASIN**: si el enlace es de Amazon, el producto se saca del enlace. Si no se puede saber cuál es, se trata como si Amazon no respondiera.
- **Única excepción: otras tiendas.** No hay dónde consultar el precio, así que sale el que escribió el dueño.

**Si el precio no ha cambiado, no se toca nada**: título, texto y ficha salen como los escribió el dueño.
Los datos con los que se programó se guardan al reservarla (`auto_data["start"]`): si el proceso cae al enviar, quien la cierra sabe de qué precio partía.

Si ha cambiado, **los textos del dueño** se conservan (`scheduled_deals/application/repricing.py`):

| Lo que dice | Qué se hace |
|---|---|
| Una cifra clara de la oferta: «70 €», «Ahorras 30 €», «-30 %» | Se cambia por la de ahora |
| Algo que puede ser falso y no se puede corregir: «por menos de 70 €», «mínimo histórico» | Se quita esa frase y se queda el resto |
| El título, si no se puede corregir | No sale: queda en error y lo dice |

El importe de otra cosa se queda («envío gratis a partir de 70 €») y el de otro día se quita («ayer estaba a 70 €»). Si con la frase se va el
enlace, vuelve debajo del título.

Lo que se quita se ve en el panel, en la programación, y queda en el registro. El texto completo sigue guardado: el de Telegram en `deals.telegram_text`
y el de la web en `scheduled_deals.description_web`. Si el precio ha bajado, «mínimo histórico» sigue siendo verdad y se queda.
En Telegram la búsqueda de frases dudosas es amplia; en la web, más estrecha, porque quitar de más estropea una ficha larga.

### 2. Las alertas en la web

- El programador emite `DealPublished` cuando el chollo ya ha salido y está en la web. Lo escucha `alerts`, con el mismo cruce que lo publicado a mano.
- No se emite al programar, en la comprobación previa, si el envío falla ni si el destino es el canal Admin.
- **Como mucho 3 sueltos por persona y día** y el resto en uno agrupado, desde [ADR-035](ADR-035-avisos-de-alertas-agrupados.md).
- **Una vez por persona y chollo**, también en lo publicado a mano: con dos alertas que coinciden llegaban dos avisos.
- Para que dos procesos no avisen a la vez, el cruce pide un turno único (desde [ADR-035](ADR-035-avisos-de-alertas-agrupados.md); antes, la fila del
  chollo). No hace falta un índice único ni borrar avisos antiguos.
- El aviso va en la misma transacción que la publicación. Si falla, la publicación se queda y ese aviso se pierde: antes eso que repetir el envío.
- Nada recorre lo ya publicado, así que el despliegue no manda avisos.

### 3. WhatsApp

Mismo criterio que Instagram y Facebook: «Publicar otra vez» sí repite un chollo antes de 24 h, y lo que lleva más de 24 h en la cola se descarta.
A diferencia de ellas, WhatsApp no manda aviso a Admin por ese descarte: el dueño no quiere más mensajes. Queda en el registro y en la lista
`errors` de `GET /v1/whatsapp/status`.

## Consecuencias

- Una frase inocente puede desaparecer de Telegram si habla de precios o lleva la misma cifra que la oferta. Es preferible a publicar un dato falso.
- Entre la consulta y el envío pasan unos segundos, y las redes publican después con su propio ritmo: si el precio cambia en ese rato, no se corrige.
- Un número entero suelto al final del título («Echo Dot 70») no se detecta: no se distingue de un modelo.
- Si el envío queda en duda, la nota de lo que se quitó solo queda en el registro.
- Sin migración ni variables nuevas.

---

<p align="center">
  <a href="../project/00-index.md">📘 Operativa</a> ·
  <a href="../guides/README.md">🔐 Guías</a> ·
  <a href="../../PROJECT_STATUS.md">🗒️ Bitácora</a>
</p>
