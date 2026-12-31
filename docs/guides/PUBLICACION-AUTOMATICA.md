# Publicación automática de chollos

**Estado (2026-12-23): en marcha desde las 19:52.** El primero salió a las 20:15.

Busca chollos en Amazon, los filtra, redacta el texto y los publica en el canal principal, la web, WhatsApp, Facebook e
Instagram. **Se instala apagada** y se maneja desde `/admin/automatico`. Por qué es así:
[ADR-029](../adr/ADR-029-publicacion-automatica-chollos.md). Variables:
[`04-configuration.md`](../project/04-configuration.md).

## Los tres modos

| Modo | Qué hace |
|---|---|
| **Apagado** | Nada: ni busca ni envía |
| **Prueba** | Envía hasta 10 ejemplos al canal Admin, uno cada 30 min entre las 8:00 y las 24:00. No crea chollos ni toca la web o las redes, y esos productos pueden salir después |
| **En marcha** | Publica cada 15, 30 o 60 min según los buenos chollos que haya en cola |

La prueba elige **igual que en marcha** (es el mismo código): sin variantes de lo ya enseñado y alternando categoría y marca.
Cuenta como publicadas las muestras de los últimos 7 días, también las de pruebas anteriores. Solo cambian el ritmo (30 min
fijos) y el tope de 10.

**Las muestras también cuentan en marcha**: las de los últimos 7 días, con sus variantes, no se repiten. El dueño las pasa a mano de
Admin al canal principal y la aplicación no lee los mensajes del canal, así que no se entera. Por eso se dan todas por publicadas,
aunque alguna no se pasara. La que Telegram rechaza no cuenta: descansa 12 horas y puede volver a salir.

El tope de 10 es por activación: desplegar una versión nueva no lo pone a cero. Para recibir más muestras hay que volver a pulsar
«Prueba».

El cambio vale desde el siguiente turno (5 min como mucho), sin reiniciar. Lo programado a mano funciona igual en los tres.

La primera prueba tarda: antes tiene que encontrar candidatos, y las búsquedas salen a los minutos 7 y 37 entre las 7:00
y las 23:59.

## Desplegar

Procedimiento general: [`08-deployment.md`](../project/08-deployment.md). Lo particular de este cambio:

1. **CI en verde** y merge `develop` → `main`, por PR. Las dos ramas están protegidas, también para administradores: exigen siete comprobaciones en verde. Si
   falla una prueba inestable, se repite el trabajo; la protección no se quita ni se rodea. La documentación posterior va igual.
2. **Elegir el momento**: sin publicaciones programadas en los próximos 15 min ni una automática a punto de salir (en marcha, sale
   una cada 15-60 min; se ve en `/admin/automatico`), fuera de los minutos 38-59 (publicador del
   blog) y lejos de las 21:00.
3. **Copia de la base de datos**: `$DOCKER exec buenchollo-db-backup sh /db_backup.sh now`
   ([`BACKUP-RESTORE.md`](BACKUP-RESTORE.md)).
4. **Share del NAS en `main`** con `git pull --ff-only`. No hay dependencias nuevas ni hay que tocar el `.env`.
5. **Reiniciar por orden**, porque la API aplica la migración y el scheduler la necesita:
   ```bash
   $DOCKER restart buenchollo-api
   # esperar a que /health/ready responda 200
   $DOCKER exec buenchollo-api alembic current   # la última de alembic/versions (head)
   $DOCKER restart buenchollo-scheduler
   ```
   **Entre los dos reinicios, no pulsar «Ejecutar ahora» en la revisión de precios** (panel de tareas programadas). La API nueva podría meter en la cola un
   chollo que vuelve, y el scheduler anterior no sabe tratarlo: fallaría en todos los turnos y no publicaría nada automático hasta reiniciarlo.

   La migración espera como mucho 3 s a que se liberen las tablas. Si algo las tiene ocupadas, falla sin cambiar nada
   (`lock timeout` en el log) y el contenedor se reinicia y lo repite solo. Si se repite más de un minuto, buscar qué las
   ocupa (una copia de la BD en curso o una transacción abierta en el editor SQL) y cerrarlo.

### Comprobar con el modo apagado

- [ ] `/health` y `/health/ready` responden 200.
- [ ] El log del scheduler muestra `autopilot_prepare` y `autopilot_discovery`, sin errores.
- [ ] `/admin/automatico` dice **Apagado**, con 0 llamadas a Amazon y sin avisos de que falte nada.
- [ ] **La siguiente publicación manual sale bien** en Admin, la web y las redes. Es lo más importante: el worker que la
      envía ha cambiado.

## Probar y encender

1. Pulsar **Prueba**. Llega un mensaje de aviso a Admin y después los ejemplos.
2. Mirar producto, precio, foto, texto y que «Ver en Amazon» abra el producto.
3. Comprobar que no ha salido nada fuera de Admin. Esta consulta debe dar 0:
   ```sql
   select count(*) from scheduled_deals where origin = 'auto';
   ```
4. Con el visto bueno del dueño, pulsar **En marcha** y confirmar.

Los dos primeros días conviene mirar en el panel los publicados, la cola, las llamadas a Amazon y qué limita la cantidad.
Y aparte, los errores de cada red, los 429 de Amazon y la transferencia de Supabase (TD-74).

## Pausar

Pulsar **Apagado**. Lo que estaba reservado y sin enviar no sale. Lo que ya entró en las colas de WhatsApp, Facebook e
Instagram sí termina de salir.

## Los que terminaron por fecha

Desde la [ADR-036](../adr/ADR-036-sin-oferta-como-catalogo.md), si la fecha la puso Amazon y vuelven a su precio de oferta, la revisión los devuelve a la web.

- **A la cola de los canales, como mucho 5 al día**, los mejores según sus puntos. Se cambia con `AUTOPILOT_DATED_RETURNS_PER_DAY` (de 0 a 100; `0`, ninguno) y
  reiniciando el scheduler. El resto se queda solo en la web y no se propone otro día.
- **Los que ya habían terminado al instalarlo** vuelven solo a la web en su primera revisión: sin alertas, sin cola y sin cambiar su fecha.
- **La fecha escrita a mano** se respeta, salvo que sean justo las 23:59, que es la que pone Amazon.

**Desplegar**: la web sale sola con la release y funciona con la API anterior. Después, la API (aplica la migración `20261231180000`) y el scheduler. No hay que lanzar nada: actúa la revisión de las 2:00.

**Comprobar a la mañana siguiente** que no ha salido nada por los atrasados (consultas de solo lectura, con `BEGIN READ ONLY … ROLLBACK`):

```sql
-- 1. Cuántos han vuelto y cuántos quedan por comprobar (tiende a 0; quedan los que Amazon no contestó y los que no revisa).
select (select count(*) from scheduled_task_run_items where transition = 'returned_to_web') as vueltos,
       (select count(*) from deals where backlog_return) as pendientes;
-- 2. Deben dar 0: en la cola por haber vuelto, y con alerta desde que volvieron.
with vueltos as (
  select d.id, d.web_only_since from deals d
  where d.web_only_since is not null and exists (
    select 1 from scheduled_task_run_items i where i.deal_id_snapshot = d.id::text and i.transition = 'returned_to_web')
)
select 'en la cola' as que, count(*) from vueltos v join autopilot_candidates c
  on c.deal_id = v.id and c.origin <> 'search' and c.proposed_at >= v.web_only_since
union all
select 'alertas', count(*) from vueltos v join notifications n on n.deal_id = v.id and n.created_at >= v.web_only_since;
-- 3. Los que sí han salido en Telegram desde entonces: solo puede ser por la búsqueda automática o a mano.
select d.slug, t.sent_at, d.web_only_since from deals d
join telegram_publications t on t.deal_id = d.id and t.sent_at >= d.web_only_since
where exists (select 1 from scheduled_task_run_items i where i.deal_id_snapshot = d.id::text and i.transition = 'returned_to_web');
```

**Los automáticos** no entran en esa cola: vuelven a la web y salen en los canales si la búsqueda los encuentra. La fecha que les pone la revisión no cuenta como
publicación; lo publicado de verdad en los últimos 7 días sigue sin repetirse.

**Volver atrás**: como en [Volver atrás](#volver-atrás), con `alembic downgrade 20261224210000` **antes** de poner el código anterior. Los que ya han vuelto siguen
activos, y la revisión los termina si dejan de cumplir. Al deshacerla, `returned_to_web` pasa a `reactivated` en el historial, porque la API anterior no conoce ese
valor y el historial de `/admin` daría error 500. Se pierde así cuáles eran los atrasados: si hacen falta las consultas de arriba, antes. Si el código anterior ya está
puesto y no se puede deshacer la migración, basta con:

```sql
UPDATE scheduled_task_run_items SET transition = 'reactivated' WHERE transition = 'returned_to_web';
```

## Chollos que vuelven

La revisión diaria de precios, de madrugada, mete en la cola dos tipos de chollo del dueño ([ADR-033](../adr/ADR-033-reofertas-a-la-cola-automatica.md)):

| En el panel | Qué es |
|---|---|
| **Vuelve a bajar** | Se publicó hace 10 días o más y vuelve a estar en oferta, o baja más |
| **Programado que no salió** | Se canceló por precio, por stock o por no llegar al 10 %, y ya cumple |

El panel dice también cuándo se publicó por última vez. Ya no llega nada de esto al canal Admin, salvo las muestras del modo prueba. Los avisos de
fallo siguen igual.

- **Reglas**: las de los demás automáticos, incluido el máximo del 50 %, los inflados y los casi iguales. Cambian cuatro cosas: el descuento mínimo es
  el 10 %, no hay precio mínimo, no se mira la marca ni el tipo de producto, y suman puntos para salir de los primeros.
- **Justo antes de salir** se consulta Amazon dos veces, al preparar y al publicar. Si no hay stock, no cumple, ha subido más de un 10 % desde que entró
  o ha recuperado el precio de la última vez, no sale.
- **Más barato que la última vez**: se compara con lo último publicado de esa ficha y del producto o una variante, a mano o no, y tiene que bajar lo que pide la revisión de
  precios (5 % si no se ha cambiado). No hace falta si desde entonces dejó de estar en oferta y ha vuelto, o si se canceló una programación del dueño.
- **Plazo**: 10 días sin publicarse, él o una variante, en cualquier canal; si `AUTOPILOT_REPEAT_DAYS` es mayor, manda ese. El que vuelve antes entra al
  cumplirlo, si sigue en oferta. La búsqueda conserva sus 7 días: con un 20 % o 15 % puede sacar antes el mismo producto.
- **Si el dueño lo tiene programado**, no entra. Si lo programa cuando ya estaba en cola, sale solo lo del dueño y el de la cola se cierra: hace falta otra bajada.
- **Si se descarta por algo pasajero** (sin stock, precio, vendedor, textos o un fallo de Telegram), la revisión lo devuelve a la cola cuando vence su plazo,
  de 12 horas o 7 días, si sigue en oferta. No se reintenta en cada turno. **A los 14 días de proponerse deja de
  intentarse**, y antes si ya no llega al 10 %: hace falta una bajada nueva.
- **Lo que el dueño quita de la cola** no vuelve en 7 días, salvo que después programe él otra y no salga por precio o stock.
- **Entrega dudosa en Telegram**: una de los últimos 10 días del mismo producto lo frena. Una anterior, no.
- **La ficha es la misma**: conserva URL, votos, comentarios, título, textos y fotos, también lo que se corrija con la automática ya reservada. La revisión pone
  al día el precio, el descuento y la fecha de madrugada, y se repasan al salir. El cupón se borra, y un texto que cite un importe, un descuento, un
  cupón, un «mínimo histórico» o uno de sus precios se cambia por uno nuevo; «relación calidad-precio» o «100 % algodón», no. El texto de Telegram lo escribe la IA de nuevo.
- **Fecha de fin**: la de Amazon sale en Telegram, pero no se guarda en la ficha. La que puso el dueño se conserva.
- **Caducan** al día siguiente, como los demás. En marcha o en prueba, la revisión los renueva cada noche, hasta 14 días, si siguen en oferta. Con el automático
  apagado no, no se avisa a nadie y al encenderlo no reaparecen: hace falta una bajada nueva.
- **Modo prueba**: enviar la muestra a Admin no lo saca de la cola. Con el mismo precio se repite a los 10 días o, si ya se ha puesto en marcha, sale en el
  canal. Los de la búsqueda hacen lo mismo a los 7.
- **Los que terminaron por su fecha de fin** también vuelven, con un tope de 5 al día en la cola ([más abajo](#los-que-terminaron-por-fecha)).
- **Los que publicó el sistema** no entran por aquí: vuelven por la búsqueda, con su mínimo del 20 % o 15 %.

Para ver los que esperan:

```sql
select origin, title, discount_pct, last_published_at, last_seen_at from autopilot_candidates where origin <> 'search' and status = 'ready';
```

## Casi iguales

Como mucho **uno de la misma marca y tipo de producto cada 24 horas**: un monitor Lenovo, unos auriculares JBL. Cuentan los del
dueño, publicados o programados, 24 horas antes y después; los suyos nunca se bloquean. Si no queda ninguno que cumpla, se
espera. Las fichas que la revisión diaria de precios reactiva sola no cuentan, porque nadie las ha publicado.
Se cambia con `AUTOPILOT_SIMILAR_HOURS` (de 0 a 720; `0` quita la regla) y el panel enseña el valor vigente.

- **Tipo**: la subcategoría de la web. Se juntan las repetidas (auriculares y auriculares Bluetooth, televisores y smart TV,
  las dos de NAS). «Varios» y «accesorios» no dicen qué es el producto: en un candidato se usa entonces la búsqueda que lo encontró.
- **Marca**: la de Amazon o la de la ficha; «Logitech» y «Logitech G» son la misma. También WD, WD_BLACK y Western Digital;
  Xiaomi, POCO y Redmi; y Anker y Soundcore. La lista está en `_SAME_HOUSE` (`domain/similar.py`).
- **Si falta la marca o el tipo, no se inventa**: ese producto no cuenta para la regla. El de «mismo producto en 7 días» sigue.

Fallos conocidos: una ficha mal clasificada cuenta como otro tipo; las submarcas que no están en
esa lista (eufy y Anker) se toman por marcas distintas; unos cascos y unos auriculares de botón son el mismo tipo.

## Dos seguidos del mismo tipo

Además, **se evita que salgan seguidos dos del mismo tipo de producto**, aunque sean de marcas distintas (unos auriculares Sony y
después otros JBL). Se mira lo último que salió y la manual que saldrá justo después, si no cabe otra automática en medio. Primero se
evita el tipo y después la categoría. Es una preferencia: si no hay otra cosa buena, sale igual, con los mismos filtros de calidad.
Las manuales ni se tocan ni se mueven. Igual en prueba y en marcha. El tipo es el de «Casi iguales»; si no se sabe, decide la categoría.

## El precio anterior: «antes», «PVP recomendado» o descartado

Amazon da un precio de referencia y dice de qué tipo es. Casi siempre es `LIST_PRICE`, el recomendado, que puede no haberse cobrado nunca.

| Dato | Tarjeta, texto, web, correo y redes |
|---|---|
| `WAS_PRICE` (Amazon dice haberlo cobrado) | «ANTES» y «Ahorras X €» |
| `LIST_PRICE`, pero nuestro historial ha visto ese precio o uno mayor | «ANTES» y «Ahorras X €» |
| `LIST_PRICE` sin nada que lo respalde, o tipo desconocido | «PVP RECOMENDADO» y, en la imagen, «Ahorras X €»; en el texto con precio, «X € menos que el PVP» |

El porcentaje va siempre solo, igual que en lo manual («-43%»): no lleva «sobre PVP» en ningún sitio.

- **Inflados, fuera**: si seguimos el producto desde hace 14 días o más, con al menos 3 días vistos, y nunca ha estado a menos de un 15 %
  del precio de referencia, se descarta. Es la regla de Chollorreria, con sus mismos valores (aquí el 15 % justo también se descarta: es
  lo que baja la propia oferta más pequeña, y verla no puede salvarla). Un margen menor castigaría a productos que
  suelen venderse algo por debajo del recomendado; uno mayor dejaría pasar referencias que nadie paga. En el panel sale como «Precio
  anterior inflado». Con menos historial no se descarta: sale como «PVP recomendado».
- **Historial**: el del buscador y el de la revisión diaria del catálogo (`price_history`). El del buscador incluye lo visto hoy, para
  que un inflado descartado no vuelva a entrar en la búsqueda siguiente.
- **Dónde se guarda**: en `deals.price_reference_type` (`amazon_list_price`, `amazon_was_price` u `own_price_history`). La revisión diaria lo
  actualiza junto con el precio. Si Amazon cambia el tipo entre preparar y publicar, no sale.
- **Lo manual no cambia**: sus chollos no llevan ninguno de esos valores. Si el dueño vuelve a programar un chollo automático o le cambia el
  precio anterior, el tipo se borra.
- **Packs**: el título corto dice las unidades solo si el de Amazon las da justo detrás del nombre y sin nada más («Router, Paquete de 3»,
  «C200 (2-Pack)»). «4 unidades», «pack de 3 cuchillas», «hasta 50 unidades» o un nombre con «con», «incluye» o «+» no cuentan: mejor que
  falte la cantidad a que sea mentira.

## Ajustar

- **Marcas**: en el panel, una por línea; con `*` al final sale antes.
- **Descuentos, horario, ritmo, casi iguales y topes**: en el `.env` del NAS. Un `restart` no lo relee: hay que recrear los servicios
  con `docker-compose -p buenchollo-api up -d --force-recreate buenchollo-api buenchollo-scheduler`.

## Si algo va mal

| Qué pasa | Qué hacer |
|---|---|
| Malos chollos o demasiados | **Apagado**; luego ajustar marcas o descuentos |
| Una red da problemas | Bajar su `*_AUTO_DAILY_TOTAL`. `0` quita el tope, no la apaga |
| Llega el aviso de que está parada | El panel dice la causa: Amazon, OpenAI o Telegram. Avisa una vez por avería |
| No publica y no avisa | Lo normal es que no haya chollos que cumplan los filtros. Mirar «Qué limita la cantidad» |
| Aviso «sin confirmar» de una manual | Telegram no respondió o hubo una caída a mitad de envío. Mirar si el mensaje llegó; no se repite solo |
| Aviso «Salió en Telegram, pero falló al guardarla» | Queda como publicada. No la repitas: puede faltar en Instagram, Facebook o WhatsApp |
| Error «Fallo de la base de datos» en una manual | No llegó a salir. Se puede volver a programar; el detalle está en el log del scheduler |

## Volver atrás

1. **Apagado** en el panel y esperar 5 min.
2. Comprobar que no queda nada a medias. **El código anterior publicaría las automáticas pendientes y repetiría lo que se
   quedó a mitad de envío**, también lo manual. Las cinco cuentas deben dar 0:
   ```sql
   select 'automáticas pendientes' as que, count(*) from scheduled_deals where origin = 'auto' and status = 'programado'
   union all
   select 'Telegram a medias', count(*) from scheduled_deals where status = 'programado' and claimed_at is not null
   union all
   select 'Facebook a medias', count(*) from facebook_posts where status = 'pending' and sending_at is not null
   union all
   select 'Instagram a medias', count(*) from instagram_posts where status = 'pending' and sending_at is not null
   union all
   select 'WhatsApp a medias', count(*) from whatsapp_posts where status = 'pending' and sending_at is not null;
   ```
   Si alguna no da 0, **no cambiar el código todavía**:
   - Dejar el scheduler en marcha 15 min y repetir la consulta: él libera las automáticas y cierra lo que quedó a medias.
     Lo que no pueda confirmar lo da por publicado, no lo repite, y avisa en Admin si era manual.
   - Si el scheduler no puede funcionar, pararlo y mirar cada caso en el canal o en la red. Lo que **sí salió**, o si hay
     duda, se marca a mano: `status = 'publicado'` en `scheduled_deals` (y se activa el chollo en el panel), o
     `status = 'published'` en la cola de esa red. Lo que **seguro que no salió** se deja como está: el código anterior lo
     enviará. Las automáticas pendientes se cancelan: `status = 'cancelado_stock'`. Después,
     borrar desde el panel los chollos nuevos que crearon, que se quedan como «programado».
   - Instagram puede tardar más de 15 min si no contesta. Vale la misma regla.

   **Para volver a un código anterior a la ADR-033 (`bf5906a` o antes) hay que deshacer antes su migración**, con el código nuevo todavía en el share, y solo
   si no hay otra posterior a `20261231180000` (`alembic heads`). Esa y la `20261224210000` también se deshacen (ADR-035 y ADR-036). Volver solo el share **no es una salida de urgencia**: en cuanto la API se reinicia, deja de
   arrancar (`Can't locate revision`). La salida rápida es «Apagado», que no toca ni el código ni la base. En el NAS:
   ```bash
   D="sudo -n /volume1/@appstore/ContainerManager/usr/bin/docker"
   $D stop buenchollo-scheduler
   ```
   - **A. La API funciona**:
     ```bash
     $D exec buenchollo-api alembic downgrade 20261223180000
     ```
   - **B. La API no arranca**: pararla primero. Con `restart: always` se reinicia sola y volvería a aplicar la migración. El `docker-compose` va con su ruta
     completa y desde la carpeta del compose:
     ```bash
     $D stop buenchollo-api
     cd <RUTA_SHARE>/BuenCholloTech/buenchollo-api
     sudo -n /volume1/@appstore/ContainerManager/usr/bin/docker-compose -p buenchollo-api run --rm --no-deps buenchollo-api alembic downgrade 20261223180000
     ```

   El `downgrade` quita de la cola los que vuelven, que el código anterior no sabe publicar. Después, sin reiniciar nada antes: volver el share al commit
   anterior desde el PC, arrancar la API (`$D restart buenchollo-api` en A, `$D start buenchollo-api` en B), comprobar `/health/ready` y arrancar el scheduler.
3. Lo normal es **dejarlo apagado y no quitar el código**: en «Apagado» ni busca, ni programa, ni publica.

   No se puede quitar la carpeta `deal_autopilot` tal cual, porque otras partes la usan: `store_search` (reglas de títulos, accesorios y enlaces, y el
   estado de la espera de Amazon), `scheduled_deals/application/publication_worker.py` (`build_auto_policy`), `app/main.py`, `app/scheduler.py` y
   `app/core/base.py`. Si aun así hay que retirarlo, es un cambio propio, con sus pruebas en `develop`: quitar el panel (`api/`), el latido y los dos
   trabajos del scheduler, y conservar `domain/`, `application/policy.py` y lo que importa. Conservar también todos los ficheros de `alembic/versions`:
   el código sin la función ignora sus columnas. Después, actualizar el share y reiniciar API y scheduler.

   **No ejecutar `alembic downgrade` hasta antes de esta migración**: hay otras posteriores, y se borrarían también sus tablas y datos
   (búsquedas sin resultado, «Buscar en otras tiendas» y el registro del mensajero).
4. Comprobar `/health/ready` y la siguiente publicación manual.

### Reinstalar después de volver atrás

**Antes de poner otra vez el código nuevo y con el scheduler parado**:

```sql
update scheduled_deals set origin = 'manual', claimed_at = null where status = 'programado';
```

Sin esto, lo que se haya vuelto a programar entretanto se tomaría por un envío a medias y se cerraría sin enviarse. Después,
seguir los pasos de «Desplegar».
