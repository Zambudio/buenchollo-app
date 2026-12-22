# Publicación automática de chollos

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

El cambio vale desde el siguiente turno (5 min como mucho), sin reiniciar. Lo programado a mano funciona igual en los tres.

La primera prueba tarda: antes tiene que encontrar candidatos, y las búsquedas salen a los minutos 7 y 37 entre las 7:00
y las 23:59.

## Desplegar

Procedimiento general: [`08-deployment.md`](../project/08-deployment.md). Lo particular de este cambio:

1. **CI en verde** y merge `develop` → `main`.
2. **Elegir el momento**: sin publicaciones programadas en los próximos 15 min, fuera de los minutos 38-59 (publicador del
   blog) y lejos de las 21:00.
3. **Copia de la base de datos**: `$DOCKER exec buenchollo-db-backup sh /db_backup.sh now`
   ([`BACKUP-RESTORE.md`](BACKUP-RESTORE.md)).
4. **Share del NAS en `main`** con `git pull --ff-only`. No hay dependencias nuevas ni hay que tocar el `.env`.
5. **Reiniciar por orden**, porque la API aplica la migración y el scheduler la necesita:
   ```bash
   $DOCKER restart buenchollo-api
   # esperar a que /health/ready responda 200
   $DOCKER exec buenchollo-api alembic current   # 20261222120000 (head)
   $DOCKER restart buenchollo-scheduler
   ```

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
Y aparte, los errores de cada red, los 429 de Chollorreria y la transferencia de Supabase (TD-74).

## Pausar

Pulsar **Apagado**. Lo que estaba reservado y sin enviar no sale. Lo que ya entró en las colas de WhatsApp, Facebook e
Instagram sí termina de salir.

## Ajustar

- **Marcas**: en el panel, una por línea; con `*` al final sale antes.
- **Descuentos, horario, ritmo y topes**: en el `.env` del NAS. Un `restart` no lo relee: hay que recrear los servicios
  con `docker-compose -p buenchollo-api up -d --force-recreate buenchollo-api buenchollo-scheduler`.

## Si algo va mal

| Qué pasa | Qué hacer |
|---|---|
| Malos chollos o demasiados | **Apagado**; luego ajustar marcas o descuentos |
| Una red da problemas | Bajar su `*_AUTO_DAILY_TOTAL`. `0` quita el tope, no la apaga |
| Llega el aviso de que está parada | El panel dice la causa: Amazon, OpenAI o Telegram. Avisa una vez por avería |
| No publica y no avisa | Lo normal es que no haya chollos que cumplan los filtros. Mirar «Qué limita la cantidad» |
| Aviso «sin confirmar» de una manual | Hubo una caída a mitad de envío. Mirar si el mensaje llegó; no se repite solo |

## Volver atrás

1. **Apagado** en el panel y esperar 5 min.
2. Comprobar que no queda ninguna automática pendiente. **Si queda alguna, el código anterior la publicaría**:
   ```sql
   select count(*) from scheduled_deals where origin = 'auto' and status = 'programado';
   ```
3. Elegir una:
   - **Conservar la migración** (recomendado): revertir en `main` el código **menos**
     `alembic/versions/20261222120000_deal_autopilot.py`, actualizar el share y reiniciar API y scheduler. El código
     anterior ignora las columnas nuevas.
   - **Deshacerla también**: con el código nuevo aún en el share, parar el scheduler, ejecutar
     `$DOCKER exec buenchollo-api alembic downgrade 20261210120000`, volver el share al commit anterior y reiniciar los
     dos. Se pierden la cola, el historial de precios y la lista de marcas; los chollos publicados se conservan.
4. Comprobar `/health/ready` y la siguiente publicación manual.
