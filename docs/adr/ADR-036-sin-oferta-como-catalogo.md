# ADR-036: Lo que no está en oferta es catálogo, y lo que terminó por fecha vuelve

- **Estado:** aceptada (2026-12-31)
- **Amplía:** [ADR-017](ADR-017-catalogo-permanente.md) y [ADR-033](ADR-033-reofertas-a-la-cola-automatica.md)

## Contexto

El 31-dic había 206 chollos activos y 823 fichas sin oferta, casi todas con precio de ese día y a la venta. Se veían apagadas, con sellos rojos, y solo
salían buscando por texto. El dueño quiere que funcionen como catálogo: que se encuentren, atraigan y lleven a la tienda.

Además, 485 habían terminado por su fecha de fin y la revisión diaria nunca las devolvía, porque la daba por puesta a mano. En realidad casi todas las
rellena Amazon (23:59). Ese día, 71 cumplían ya las reglas para volver.

## Decisión

### En la web

- **Mismo aspecto que un chollo**, con «Actualmente no está en oferta» en gris. Sin precio tachado, descuento ni «Ir a la oferta»: el botón dice «Ver en Amazon».
- **En la búsqueda, `/explorar` y las categorías**, en la misma lista y siempre detrás de lo vigente, contando en los totales. Con descuento mínimo no
  salen. Portada, novedades, «lo mejor de hoy», relacionados y rankings siguen siendo solo de ofertas.
- **Precio**: el último comprobado, con su antigüedad. Hay tres casos:

| Última comprobación | Qué se enseña |
|---|---|
| Con stock, de menos de 24 h (o de otra tienda, avisando de que puede haber cambiado) | Precio y «Último precio, hace N h» |
| Sin stock o retirado | «Sin stock en la última comprobación», sin precio: no se puede comprar a esa cifra |
| Nunca, o de Amazon con más de 24 h | «Consulta el precio en Amazon» |

- **Buscadores**: una categoría se indexa si tiene alguna ficha, aunque no haya ofertas, y se pagina con enlaces. La ficha sigue sin publicar precio en sus datos estructurados, y
  el título y la descripción solo hablan de precio cuando la ficha lo enseña.

### La vuelta de lo que terminó por fecha

- **Vuelve** si está a su precio de oferta o por debajo, con stock y al menos un 10 %. Se le quitan la fecha pasada y el cupón, para que no caduque otra vez.
- **Si la fecha la escribió una persona, no vuelve sola.** Se reconoce porque no son las 23:59 de Madrid. Una escrita a mano a esa hora no se distingue.
- **Como mucho 5 al día entran en la cola de los canales** (`AUTOPILOT_DATED_RETURNS_PER_DAY`), los de más puntos según la propia cola. Al acabar una campaña
  de Amazon pueden volver 20 o 37 en una noche. El resto se queda en la web y no se acumula. Las alertas siguen su camino, con el tope de la [ADR-035](ADR-035-avisos-de-alertas-agrupados.md).
- **Los atrasados vuelven solo a la web**: sin alertas, sin cola y con su fecha de publicación. La migración los marca (`deals.backlog_return`) y la marca se
  quita cuando cada uno se comprueba con éxito. Si la revisión se corta, se repite, Amazon falla o no da el precio, los que faltan siguen marcados. Constan como `returned_to_web`.

`deals.web_only_since` guarda cuándo volvió así: lo propuesto antes a la cola deja de valer y lo que no entró esa noche no se propone después.

## Alternativas descartadas

- **Que los atrasados siguieran el camino normal**: decenas de alertas y publicaciones de golpe.
- **Una lista fija de los 71**: el precio cambia; se decide con el del momento.
- **Una sección aparte para lo que no está en oferta**: es lo que había, y dejaba fuera categorías y `/explorar`.

## Consecuencias

- Migración `20261231180000`: dos columnas en `deals`. El código anterior funciona con ella puesta.
- La web nueva funciona con la API anterior: enseña lo de siempre hasta que se actualiza.
- Los listados crecen. Para no gastar transferencia de Supabase ([ADR-028](ADR-028-presupuesto-transferencia-supabase.md)), la tarjeta descarga solo la primera foto; el resto, al pasar el ratón.
  Los listados no leen los textos largos de la base de datos, y las categorías usan `/v1/deals`, que Cloudflare guarda 30 s (`/v1/deals/page`, no).
- Un producto que volvió solo a la web puede salir en los canales si la búsqueda automática lo encuentra por su cuenta, con sus reglas de siempre.
- Los automáticos vuelven a los canales solo así. La fecha que les pone la revisión ya no cuenta como publicación para los 7 días sin repetir, tampoco si terminaron
  por precio. Lo que salió de verdad en ese plazo sigue bloqueado.
- «Los chollos de la semana» no cuenta los que han vuelto así.
- Desplegar, comprobar y volver atrás: [`PUBLICACION-AUTOMATICA.md`](../guides/PUBLICACION-AUTOMATICA.md#los-que-terminaron-por-fecha).

---

<p align="center">
  <a href="../project/00-index.md">📘 Operativa</a> ·
  <a href="../guides/README.md">🔐 Guías</a> ·
  <a href="../../PROJECT_STATUS.md">🗒️ Bitácora</a>
</p>
