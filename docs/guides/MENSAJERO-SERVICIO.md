# Mensajero de Telegram: el servicio del NAS

Publica en el canal principal con la cuenta del dueño, para que los posts conserven los **iconos animados**. Si no puede, publica el bot, sin
animación. Nunca salen los dos. Por qué es así: [diseño](../superpowers/specs/2026-12-22-mensajero-telegram-design.md) y [ADR-031](../adr/ADR-031-mensajero-telegram.md).

**Estado (2026-12-23): instalado y encendido desde las 17:18**, con el servicio en `9c115a9`. El canal principal sale por el mensajero y Admin,
por el bot. Primer envío real a las 20:15, correcto. En el PC ya no hay sesión. `TELEGRAM_OPS_CHAT_ID` sigue vacío.

## Apagarlo

| Cuándo | Cómo |
|---|---|
| **Ya mismo** | Parar el contenedor `buenchollo-mensajero` (Container Manager o `docker stop buenchollo-mensajero`). El siguiente post sale por el bot |
| Del todo | `TELEGRAM_RELAY_ENABLED=false` en el `.env` del NAS y recrear la API y el scheduler |

Un reinicio del NAS puede volver a arrancar un contenedor parado: para dejarlo apagado, usa también la segunda forma.

## Instalar

Desde Git Bash en el PC del dueño, en una copia del repo. `C` es el commit revisado. Cada paso se comprueba antes de seguir.

```bash
C=<commit de 40 caracteres>
nas() { ssh -o BatchMode=yes nas-zambu "$@"; }
D="sudo -n /volume1/@appstore/ContainerManager/usr/bin/docker"
ENV=<ruta en el NAS de buenchollo-api/.env>
compose() { git show "$C:telegram-mensajero/compose.yml" | sed "s/\${MENSAJERO_VERSION[^}]*}/$C/" | nas "$D-compose --env-file '$ENV' -f - $*"; }
```

**1. Token.** Añade al `.env` del NAS `TELEGRAM_RELAY_TOKEN=` con el resultado de `openssl rand -hex 32`, sin mostrarlo. Deja `TELEGRAM_RELAY_ENABLED=false`.

**2. Imagen y volumen**, desde git y no desde la carpeta compartida, donde «Todos» puede escribir:

```bash
git -c core.autocrlf=false archive "$C:telegram-mensajero" | nas "$D build -t buenchollo-mensajero:$C -"
compose create
```

El NAS avisa de que su núcleo no admite el límite de procesos y lo descarta. El de memoria no da aviso.

**3. Trasladar la sesión.** Con la ventana del acceso directo cerrada:

```bash
F="mensajero.session claves.json estado.json"
VOL="$D run --rm -i --network none -v buenchollo-mensajero-sesion:/data buenchollo-mensajero:$C"
tar -C ~/.buenchollo-mensajero -cf - $F | nas "$VOL sh -c 'umask 077 && tar -xf - -C /data'"
(cd ~/.buenchollo-mensajero && sha256sum -b $F)
nas "$VOL sh -c 'cd /data && sha256sum -b $F'"
```

Solo si las tres huellas coinciden, borra la del PC: `rm ~/.buenchollo-mensajero/mensajero.session`. **Hasta entonces no arranques nada**: la misma
sesión en dos sitios a la vez puede hacer que Telegram la cierre.

**4. Comprobación previa.** La API compone un chollo real tal como lo mandaría al servicio y la comprobación lo publica **solo en el canal
privado de prueba**. No lee ningún otro chat. El primer comando, en `buenchollo-api/` con sus dependencias (vale el entorno local):

```bash
python scripts/relay_sample.py > /tmp/peticion.json
nas "$D run --rm -i --read-only --tmpfs /tmp --cap-drop ALL --security-opt no-new-privileges --memory 192m \
  -v buenchollo-mensajero-sesion:/data buenchollo-mensajero:$C python -m mensajero.previa" < /tmp/peticion.json
```

Tiene que acabar en `RESULTADO: SIRVE`, que exige iconos, enlaces, formato y foto. Si no, para aquí: todo sigue saliendo por el bot.

**5. Arrancar el servicio**, todavía sin usarlo: `compose up -d`.

**6. Desplegar la API** ([`08-deployment.md`](../project/08-deployment.md)), pero **recreando** los contenedores: un `docker restart` no lee el token nuevo
del `.env`. Desde la carpeta de la API en el NAS: `docker-compose -p buenchollo-api up -d --force-recreate buenchollo-api buenchollo-scheduler`.
Al arrancar crea la tabla `telegram_relays`. Después comprueba que el mensajero se ve:

```bash
nas "$D exec -i buenchollo-scheduler python -" <<'PY'
from app.core.config import get_settings
from app.modules.telegram.infrastructure.relay_client import RelayClient
s = get_settings()
h = RelayClient(s.telegram_relay_url, s.telegram_relay_token).health()
print("sin respuesta" if h is None else (h.ready, h.reason))
PY
```

Hasta aquí todo sigue **apagado**: los posts salen por el bot, como siempre. Lo que sigue lo **enciende**.

**7. Encender**, con `(True, None)` en el paso anterior. Antes conviene poner `TELEGRAM_OPS_CHAT_ID`: sin él, los avisos dependen de que el dueño haya
abierto el chat con el bot. Después, `TELEGRAM_RELAY_ENABLED=true` en el `.env` y
`docker-compose -p buenchollo-api up -d --force-recreate buenchollo-api buenchollo-scheduler`.

**8. Primer post** en el canal principal: iconos animados, sin remitente, una sola vez, y registrado con su identificador:

```sql
SELECT state, message_id, reason, created_at FROM telegram_relays ORDER BY created_at DESC LIMIT 5;
```

**Desde ese momento** no hay que reenviar a mano lo que ya sale en el canal principal: el chollo saldría dos veces.

## Chollos manuales

Al publicar o programar, el panel propone **«Canal General»**, que es el principal, y enseña el **destino** junto a los botones. «Canal Admin» sigue ahí
para revisar algo antes: sale por el bot, sin iconos animados. Al editar o mover una programación se conserva su canal.

- El texto escrito a mano sale tal cual, con sus emojis y en negrita. Los signos de formato (`**`) se ven como texto.
- **Con foto caben 1024 caracteres.** El panel no deja pasar más, porque el bot no podría hacer de respaldo.
- **Si el precio cambia** antes de la hora, el texto se conserva y se ponen al día las cifras claras. Las frases que podrían ser falsas se quitan y se ven en
  la programación. Si el título habla de la oferta y no se puede corregir, no sale: queda en error ([ADR-034](../adr/ADR-034-programados-con-precio-real.md)).
  Una cifra en letra y sin «euros» («se queda en setenta») no se detecta.

### Descuento mínimo: 10 %

Un chollo manual por debajo del 10 % no se publica. Cuenta el porcentaje que se enseña, redondeado: 9,5 % pasa como 10 % y 9,4 % no. Se comprueba:

- **al publicar, programar, editar o mover**, también si es solo en la web: sale un aviso con el porcentaje y no se guarda. Como borrador sí;
- **antes de la hora, con el precio de Amazon**: no sale en Telegram, la web ni las redes. En el calendario queda «Cancelado por precio» con el motivo, sin
  reintentos, llega un aviso al canal Admin y la ficha vuelve a borrador. Si era un chollo ya publicado que se
  volvía a lanzar, su ficha sigue en la web;
- **en la revisión diaria de precios**: una oferta terminada no vuelve a la web, y un borrador aparcado por precio o stock sale como «Sin oferta». El que no salió por
  no llegar al 10 % sigue en borrador hasta que llegue; entonces entra en la [cola automática](PUBLICACION-AUTOMATICA.md#chollos-que-vuelven).

Los chollos que ya están activos en la web por debajo del 10 % no se retiran, y se pueden seguir editando.

Sin precio anterior no hay nada que medir: se publica, sin tarjeta de rebaja. Los automáticos tienen su propio mínimo, más alto. Como el
redondeo es ahora el mismo en todas partes, un automático cuyo descuento cae justo en ,5 al recalcularlo puede enseñar un punto más que antes. El
número está en `app/core/discount.py`.

### Avisos: siempre al canal Admin

Los avisos de un chollo que no sale (precio, stock, descuento o error al enviarlo) van al canal Admin, sea cual sea el destino del chollo. Al canal
principal nunca llega ninguno.

### Pasar al principal las que ya estaban programadas

`scripts/manuals_to_main.py` cambia solo el canal, y solo en las manuales todavía programadas, con canal Admin y a más de 15 minutos de su hora. Sin
`--apply` enseña cuáles serían y no guarda nada. Lo que ya salió en Admin no se toca: eso se reenvía a mano.

```bash
nas "$D exec buenchollo-api python scripts/manuals_to_main.py"
nas "$D exec buenchollo-api python scripts/manuals_to_main.py --apply --backup /tmp/manuales.json"
nas "$D exec buenchollo-api cat /tmp/manuales.json"   # guárdala fuera: el contenedor la pierde al recrearse
nas "$D exec buenchollo-api python scripts/manuals_to_main.py --undo /tmp/manuales.json"   # vuelta atrás; con --apply, de verdad
```

## Vuelta atrás

1. **Apagarlo**, como arriba. Con esto basta: el código nuevo con el interruptor apagado publica igual que antes.
2. **Quitar el servicio**: `compose down`. Para borrar también la sesión: Telegram > Ajustes > Dispositivos > *BuenCholloTech mensajero* > Cerrar
   sesión, y `docker volume rm buenchollo-mensajero-sesion`.
3. **Volver a la API anterior**. Antes de cambiar el código hay que deshacer la migración; si no, la API antigua no arranca porque no la conoce:
   `docker exec buenchollo-api alembic downgrade 20261223150000`.
   Solo mientras `20261223180000` sea la última migración (`alembic heads`): si hay otras posteriores, se desharían también. En ese caso,
   conserva los ficheros de `alembic/versions` y quita solo el código.

## Si se cierra la sesión

Llega **un** aviso privado del bot (a `TELEGRAM_OPS_CHAT_ID` o, si está vacío, al chat del dueño con el bot; si nunca lo ha abierto, solo queda en el
registro). Los chollos siguen saliendo por el bot. Para recuperarla:

1. El dueño hace doble clic en **Autorizar mensajero de Telegram** y escanea el QR. El acceso directo tiene que ser de un commit que incluya la fase 2.
2. `docker stop buenchollo-mensajero`, repetir el paso 3 de la instalación y arrancarlo.

Si lo que se pierde es el **volumen**, la sesión antigua sigue abierta en Telegram: ciérrala además en Ajustes > Dispositivos.

## Actualizarlo

Pasos 2 y 5 con el commit nuevo. Se reinicia solo ese contenedor. Un despliegue de la API no lo toca.

## Qué mirar

`docker logs buenchollo-mensajero` dice por qué no está listo o por qué ha rechazado algo. No contiene textos, claves ni datos de la cuenta.

| Motivo | Qué significa |
|---|---|
| `sin sesión` | No se ha trasladado la sesión al volumen |
| `sesión cerrada` | Telegram la ha cerrado: apartado anterior |
| `cuenta sin Premium`, `… no puede publicar en el canal principal`, `… firma los mensajes` | Hay que corregirlo en Telegram |
| `Telegram pide esperar …`, `en pausa por orden de Telegram`, `tope diario` | Se reanuda solo |

## Publicaciones dudosas

Si se corta la conexión al enviar, el mensajero lo busca en el canal. **Nunca lo publica otra vez.** El scheduler pregunta cada 5 minutos y, pasados 10,
lo da por «sin confirmar». Entonces:

- aparece arriba en todo el panel de administración, hasta pulsar **Revisada**;
- llega **un** aviso privado con todas (al mismo chat que el de la sesión; si no hay chat privado o no lo admite, al grupo de administración).

Hasta que se resuelve (unos 15 minutos como mucho) ese producto no se puede publicar en el canal principal, ni confirmando. Después:

- **Si está en el canal**, pulsa **Revisada**.
- **Si no está**, pulsa **Revisada** y publícalo o prográmalo otra vez. Sin revisarla, una programada de ese producto queda en error y avisa.

Una programada en duda se ve como «Comprobando si salió en Telegram» y acaba publicada, si salió, o en error.

## Límites

- Solo escribe en el canal público `buenchollotech`, fijado en `mensajero/canal.py`. Solo lee los últimos 50 mensajes de ese mismo canal, y solo para resolver una duda. La comprobación previa solo usa el canal privado de prueba.
- **Quien administre el NAS puede leer el volumen**, y con él la cuenta. El volumen no entra en la copia de la base de datos ni en la carpeta
  compartida; no lo incluyas en copias del NAS.
- La API no edita ni borra mensajes. Hazlo desde Telegram: si lo editara el bot, perdería los iconos.
