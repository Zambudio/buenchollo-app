# Mensajero de Telegram con iconos animados

Fecha: 2026-12-22, revisado el 2026-12-23. Estado: **fase 1 probada con la cuenta real** (conserva iconos, formato y enlaces, sin remitente);
**fase 2 instalada y encendida el 2026-12-23**. Guías: [autorizar la cuenta](../../guides/MENSAJERO-TELEGRAM.md) e
[instalar el servicio](../../guides/MENSAJERO-SERVICIO.md). Decisión: [ADR-031](../../adr/ADR-031-mensajero-telegram.md).

## Problema

Los posts que el bot publica en el canal principal pierden los iconos animados (custom emoji). Si el dueño pasa a mano
el mensaje desde el chat de admin, se conservan. Se quiere automatizar ese paso con su cuenta, sin que salga el remitente.

**Causa**, según la [Bot API](https://core.telegram.org/bots/api#formatting-options): un bot solo puede usar custom
emoji si ha comprado un nombre de usuario adicional en Fragment, o en mensajes que envía él mismo a chats privados, grupos y
supergrupos si su dueño tiene Premium. Los **canales** no están en la lista.

**Alternativa oficial, sin sesión personal**: comprar ese nombre de usuario en Fragment para el bot. El envío actual ya manda las
entidades, así que en principio no haría falta código. Tiene un coste y no se ha comprobado. El dueño ha elegido su
cuenta; queda anotado por si la prueba sale mal o prefiere no guardar una sesión en el NAS.

## Cómo se envía hoy

| Paso | Dónde |
|---|---|
| Texto y entidades (`custom_emoji`, `text_link`, `bold`; posiciones UTF-16) | `telegram/application/post_generator.py`, `build_entities` |
| Tarjeta de oferta o, si no hay, foto original | `telegram/application/deal_photo.py`, `render_card` y `send_deal_post` |
| Llamada a la Bot API (`sendPhoto` con `caption_entities`, o `sendMessage`) | `telegram/infrastructure/telegram_bot.py`, `send_photo_bytes` y `send_preformatted` |
| Quién lo pide | Panel (`telegram/api/router.py`) y programaciones (`scheduled_deals/application/publication_worker.py`) |

- Los posts **no llevan botones**: ningún envío usa `reply_markup`. Que la copia los pierda no afecta hoy.
- `send_deal`, el envío rápido en MarkdownV2, no usa custom emoji y queda fuera.
- `send_deal_post` ya distingue un rechazo de una entrega dudosa (`last_delivery_unknown`) y no repite la dudosa.
- La rama `Zambudio/chollos-automaticos` añade `telegram/application/post_sender.py` (`send_post`), punto común de lo
  programado y lo automático, y reserva cada programación en la BD (`claimed_at`) antes de enviarla.

**Punto de entrada de la fase 2**: justo encima de `send_deal_post`, por donde pasan panel y programaciones, y solo si el destino es el
canal principal.

## Fase 1: la prueba

Carpeta propia, `telegram-mensajero/`, separada de la API: la sesión y su librería no deben estar en el proceso expuesto a internet.

**Librería**: Telethon 1.46.0, porque es la que tiene mantenimiento activo (versión del 2026-11-17, repositorio
en Codeberg con cambios en diciembre) y ya se usa en otro proyecto de la casa. Pyrogram no publica desde 2023; Kurigram, su
fork activo, sería el recambio. Aviso: el repositorio de Telethon en GitHub está archivado; el vigente es el de Codeberg.

**Recorrido**: un acceso directo pide las claves de aplicación, inicia sesión con un código QR, crea un canal privado de prueba,
publica un mensaje con los iconos de los posts reales, lo pasa de las dos formas, lee el resultado y deja un informe sin datos personales.

**Claves de aplicación**: `my.telegram.org` es la única vía que [documenta Telegram](https://core.telegram.org/api/obtaining_api_id), con una
aplicación por número de teléfono. Las que vienen en el código de sus aplicaciones están limitadas y sus
[condiciones](https://core.telegram.org/api/terms) exigen unas propias. Solo se evita sin sesión personal, con la alternativa de Fragment.

| Riesgo | Decisión |
|---|---|
| La sesión da acceso a toda la cuenta | Fuera de cualquier repositorio, en carpeta dedicada con permisos solo para el usuario; si no se pueden restringir, no se inicia sesión |
| Código modificable por otros en `Z:` | El acceso directo está en el PC y ejecuta una copia temporal del commit revisado: git comprueba el contenido por su hash |
| Dependencias en un proceso con acceso a la cuenta | Todas fijadas con hash, también la que compila `pyaes` (`requirements-build.txt`) |
| El código podría tocar otros chats | `Gateway` revisa cada petición de la prueba contra una lista cerrada: crear su canal, escribir en él y releer lo creado |
| Escribir en el canal principal o en el de admin | El destino tiene que ser un canal propio, privado y con el título de prueba; se comprueba también al reanudar. Antes de cada envío se mira que el dueño sea el único miembro |
| Las claves se quedan en el portapapeles | Se borra solo ese elemento, también del historial de Windows, y se vuelve a mirar. Sin confirmación, o con la sincronización activa, se avisa al dueño |
| Cortes de red | Límite de tiempo en la conexión y en cada petición. Lo que se cortó al enviar o al crear el canal es dudoso y no se repite solo |
| Crear dos canales | Se anota antes de pedirlo. Si no llega la respuesta, se busca por su nombre exacto; si no aparece, se crea y el informe avisa de que puede haber otro vacío |
| Llegan mensajes de otros chats | Avisos activos solo durante el inicio de sesión, porque Telegram anuncia así que se ha escaneado el QR |
| Reintentos ciegos | Telethon repite por defecto; aquí, `request_retries=0` y sin esperas automáticas. Un `FloodWait`, un límite o un envío dudoso detienen la prueba. Si el dueño la reabre, solo se repite el paso sin confirmar: como mucho, un mensaje de más en su canal de prueba |
| Decir que no se ve el remitente cuando sí | Solo es «no» en un canal y sin ningún rastro de autor; lo dudoso es «no se sabe» y no cuenta como válido |
| Cuenta sin Premium | Se comprueba antes de crear nada; se dice y se para |

La prueba decide entre dos métodos. Si sirven los dos, **se prefiere el reenvío** (`drop_author`): es una sola petición, no
reconstruye nada y es lo más parecido al gesto manual.

## Fase 2: servicio en el NAS

### Plan, en cinco puntos

**1. Los tres ajustes de la revisión**

- *Copia restaurada*: el identificador de la base de datos del servicio **es nuevo en cada arranque** y no se guarda en ella. Restaurar
  una copia exige parar y arrancar, así que siempre cambia, sin depender de que nadie se acuerde.
- *Corte de luz*: SQLite sin WAL y con `synchronous=EXTRA`, que es `FULL` y además asegura en disco el borrado del diario. Sin WAL, `FULL`
  solo aún puede perder la última reserva ([documentación](https://www.sqlite.org/pragma.html#pragma_synchronous)). Un test lo comprueba.
- *`fallido`* es final y no cuenta como «en curso». Reintentar abre un encargo nuevo (`clave.2`); el antiguo ya no puede publicar.

**2. Encaje con lo instalado**

- Lo automático (188, 200), lo programado a mano y el panel ya comparten el mismo envío. El mensajero se pone ahí y **solo actúa si el
  destino es el canal principal**; Admin y las pruebas siguen saliendo por el bot.
- **Cambio de método: el servicio escribe el post directamente en el canal; no lo reenvía desde el chat de admin.** La prueba dio por buenos
  los dos. Reenviar obligaría a publicar antes cada chollo automático en Admin y a dar permiso de lectura. Así el servicio **no lee ese chat** y es
  una operación en vez de dos.
- El `message_id` es el del canal, lo publique quien lo publique: registro, enlaces y las demás redes no cambian. El dueño edita y borra desde
  Telegram como siempre. La API no edita ni borra mensajes. Si algún día lo hace el bot, al editar se perderían los iconos.
- El envío rápido en MarkdownV2 (`send_deal`) sigue por el bot: la web ya no lo usa.

**3. Si falla, sale por el bot y nunca dos veces**: la regla y los estados de abajo.

**4. Límites**

- El servicio busca el canal entre los públicos que administra la cuenta y exige el nombre `buenchollotech`, **escrito en el código**, y que su
  identificador sea el que pide la API. Cada petición a Telegram pasa por una lista cerrada; el único destino de escritura es ese canal.
- Un envío cada 15 s como mucho y 100 al día (lo automático no pasa de 64). Tras un `FloodWait` no se pide nada hasta que vence; si
  Telegram limita la cuenta, 24 h de pausa. Mientras tanto publica el bot.
- Aviso al dueño si se cae la sesión, una vez, y si alguna publicación no salió o no se sabe, en un solo mensaje. Por el chat privado del bot.
- Interruptor: parar el contenedor surte efecto en el siguiente post. `TELEGRAM_RELAY_ENABLED=false` lo apaga del todo.

**5. La sesión**

- **Se traslada la del PC al NAS**; no se crea otra. Crear otra exigiría al dueño otro QR. Se copia al volumen por SSH, sin archivos
  intermedios, se comprueba y **se borra del PC antes de arrancar**: nunca está en uso en dos sitios. Un bloqueo impide además dos procesos
  sobre el mismo volumen.
- Volumen de Docker propio, fuera de la carpeta compartida y de las copias de la base de datos. Contenedor sin puertos, sin privilegios, con el
  sistema de archivos en solo lectura y 192 MB como máximo.
- La imagen se construye **desde el commit de git enviado por SSH**, no desde la carpeta compartida, donde podría cambiarla cualquiera.
- Registros: solo estados y tipos de error; ni textos, ni claves, ni datos de la cuenta.

**Comprobación previa**: `python -m mensajero.previa` recibe la misma petición que la API manda al servicio, con un chollo real
(`buenchollo-api/scripts/relay_sample.py`), la publica **solo en el canal privado de prueba** con el mismo código que usará el servicio y compara
el resultado. No lee el chat de admin: la primera versión lo hacía y la cuenta no ve allí ninguna foto.

### Quién decide qué

- El **servicio** responde de que una clave se envíe como mucho una vez.
- La **API** responde de que, para una clave, publique el mensajero **o** el bot, nunca los dos.

**La regla: el bot solo publica si nunca se llamó al mensajero o si este ha confirmado por escrito que no lo ha enviado ni lo enviará.**
Un error de red, un tiempo agotado o un servicio caído después de llamar no son esa confirmación.

### Recorrido

1. La API prepara el post (tarjeta o foto, texto y entidades) y pregunta al servicio si está listo (`GET /health`).
2. Abre el encargo en `telegram_relays`, **confirmado antes de seguir**: `llamando` si está listo, `bot_enviando` si no.
3. `POST /relays` con clave, canal, texto, entidades, foto y caducidad.
4. El servicio se conecta, comprueba canal, Premium y firmas, sube la foto y espera su turno. Solo entonces **reserva** la clave y envía.
5. `enviado`: la API guarda el `message_id` y todo sigue como si lo hubiera publicado el bot. `rechazado`: publica el bot. Cualquier otra cosa: **anular**.

### Estados en la API

`llamando` → `enviado` | `dudoso` | `bot_enviando`; `bot_enviando` → `enviado` | `sin_confirmar` | `fallido`; `dudoso` → `enviado` | `no_salio` | `sin_confirmar`

- Abiertos: `llamando`, `bot_enviando` y `dudoso`. Un índice único impide abrir otro del mismo producto mientras tanto, por cualquier vía.
- Finales: `enviado`, `fallido` (no salió y quien lo pidió lo sabe), `no_salio` y `sin_confirmar`. Los dos últimos se ven en el panel y se avisan.
- Cada paso es un `UPDATE … WHERE estado = <anterior>` confirmado **antes** de la acción externa. Quien no cambia ninguna fila no publica.
- **Un solo plazo**: a los 10 minutos de abrirse, lo que siga abierto pasa a `sin_confirmar`, también lo que dejó a medias un proceso que cayó.
- **Un solo reloj**, el de la base de datos: `created_at` al abrir y `closed_at` al saber cómo acabó.

### Estados en el servicio

SQLite con `clave` única: `preparando` → `reservado` → `enviado` | `rechazado` | `dudoso`; `dudoso` → `enviado`; y `anulado`.

- **Aceptar** guarda el texto como `preparando` antes de esperar turno. **Reservar** es una sola sentencia: solo envía quien la cambia, y no si ha caducado.
- **Anular** (`POST /relays/{clave}/cancel`): si la clave no existe o se está preparando, queda `anulado`; si no, devuelve su estado. Una petición
  retrasada encuentra `anulado` y no envía.
- Al arrancar, `preparando` pasa a `rechazado` (es seguro que no se envió) y `reservado` a `dudoso`. Las claves no se borran; el texto, en cuanto se resuelve.

### Resolver una duda

1. El servicio espera 20 s, se vuelve a conectar y lee los últimos 50 mensajes del canal principal. La lista cerrada solo permite esa lectura.
2. Busca el mismo texto, publicado desde que llegó el encargo y que no sea de otro encargo conocido. Si está: `enviado`.
3. Si no está o no se puede leer, sigue `dudoso`. La API pregunta cada 5 minutos (`GET /relays/{clave}`) y cada pregunta lo vuelve a buscar.
4. Al acabar el plazo, `sin_confirmar`: marca en el panel y un aviso privado con todas. **Nadie lo publica otra vez** si el dueño no lo pide.

Lo que envió el bot no se puede mirar (la Bot API no lee el canal): va directo a `sin_confirmar`.

**Programadas**: una del dueño en duda activa su ficha web y las demás redes, pero sigue reservada hasta el final. Entonces queda publicada, si salió, o
en error. **Coste**: en un corte raro un chollo puede no salir, pero siempre con aviso.

**Se quitó la repetición automática** (publicar una vez más lo que no se veía). Se cubrió tres veces y cada revisión encontró otro hueco: dos mensajes, o
ninguno sin aviso. `test_telegram_no_repeat_integration.py` recorre origen, vía, momento del corte y reinicio, y guarda los casos E1 a E4.

### Anular antes de usar el bot

Desde `llamando`, la API pide la anulación durante 10 s y decide solo con la respuesta:

| Respuesta | Encargo |
|---|---|
| `anulado`, del mismo arranque que en el paso 1; o `rechazado` | `bot_enviando` |
| `enviado` | `enviado`, con su `message_id` |
| `reservado` | Se está enviando: se vuelve a preguntar; al acabar el plazo, `dudoso` |
| `dudoso`, `anulado` de otro arranque o sin respuesta | `dudoso` |

### Una clave por publicación

- **Programaciones**: su id y el instante de la reserva (`claimed_at`), que ya impedía repetirlas.
- **Panel**: la genera el navegador al abrirse. Doble clic y reintentos envían la misma.
- **Dos claves para lo mismo** (dos pestañas, panel y programación): índice único por canal y producto de Amazon (o chollo, o texto) sobre
  los encargos en curso. El segundo no publica.
- **Repetir un chollo que salió hace menos de 10 minutos**: se rechaza; si quedó en duda, hasta marcarlo como revisado. Desde el panel se puede confirmar con «Publicar otra vez».

### Casos de fallo

| Situación | Qué se hace |
|---|---|
| Interruptor apagado | Bot, como antes de instalarlo |
| Servicio parado o no listo, foto que no se puede descargar | Bot, sin animación |
| Telegram lo rechaza (4xx), sesión revocada, cuenta limitada, `FloodWait`, sin Premium, firmas activadas, tope diario, petición caducada | `rechazado`: bot |
| Corte al conectar o al subir la foto | Aún no se ha enviado nada: `rechazado`, bot |
| Corte, tiempo agotado o 5xx **al enviar** | `dudoso`: el servicio lo busca en el canal. No se repite |
| La API no recibe respuesta | Anular; sin respuesta clara, `dudoso` |
| El servicio envió, cayó antes de responder y volvió | `enviado` o `dudoso`; nunca bot |
| Cae la API a mitad | Se busca igual; la programación espera el resultado y no se reenvía |
| Una programada choca con el mismo chollo, confirmado hace menos de 10 minutos | Se cierra como publicada, sin repetirlo |
| Una programada choca con una duda sin revisar | No sale: queda en error y avisada |
| Una automática choca con cualquiera de las dos, o con una duda abierta | Salta ese producto y sigue con otro |
| Llega sin iconos | Se da por publicado y queda en el registro |

### Riesgos que acepta el dueño

- Quien controle el NAS como administrador controla la sesión y, con ella, su cuenta. Se revoca en Ajustes > Dispositivos.
- Telegram puede limitar una cuenta personal por uso automatizado. El volumen es bajo, pero no hay garantía.
- Si la cuenta pierde Premium o el permiso en el canal, los posts vuelven a salir sin animación.

### Sin comprobar hasta la comprobación previa

Que un post **con foto** subida por el servicio conserve los iconos, y el paso de la sesión al NAS con la cuenta real.
