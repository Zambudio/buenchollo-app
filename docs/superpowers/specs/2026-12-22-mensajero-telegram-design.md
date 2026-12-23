# Mensajero de Telegram con iconos animados

Fecha: 2026-12-22. Estado: **fase 1 construida** (un doble clic: autorizar la cuenta y prueba); el servicio de la fase 2 está solo
diseñado y depende del resultado de la prueba. Guía: [`MENSAJERO-TELEGRAM.md`](../../guides/MENSAJERO-TELEGRAM.md).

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

**Punto de entrada**: dentro de `send_deal_post`, por donde pasan panel y programaciones, y solo si el destino es el canal
principal. Se hará cuando esa rama esté integrada; esta fase no toca ese código.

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

## Fase 2: servicio en el NAS (sin construir)

### Piezas

- **Contenedor `buenchollo-mensajero`**, como `buenchollo-whatsapp`: sin puerto publicado, solo accesible desde la red
  de Docker, con un token compartido.
- **Sesión propia, creada en el NAS** con un inicio de sesión aparte. No se copia la del PC: usar la misma desde dos sitios
  a la vez puede hacer que Telegram la invalide. Su volumen va fuera de la carpeta que sincroniza SynologyDrive.
- **Origen y destino fijos en su configuración.** Quien llama no elige chats: si la API se viera comprometida, solo podría
  pasar mensajes del chat de admin al canal.
- El canal principal pasa a ser destino permitido **solo en el servicio**; la herramienta de prueba sigue sin poder usarlo.
- **Interruptor** `TELEGRAM_RELAY_ENABLED`, apagado por defecto. Apagado, todo sale por el bot como hoy.

Requisitos: cuenta con Premium, permiso para publicar en el canal principal y **firmas desactivadas** en él (con ellas saldría el nombre).

### Quién decide qué

- El **servicio** responde de que una clave se envíe como mucho una vez.
- La **API** responde de que, para una clave, publique el mensajero **o** el bot, nunca los dos.

**La regla: el bot solo publica si nunca se llamó al mensajero o si este ha confirmado por escrito que no lo ha enviado ni lo enviará.**
Un error de red, un tiempo agotado o un servicio caído después de llamar no son esa confirmación.

### Recorrido

1. La API crea el encargo en su BD (`telegram_relays`) con su clave.
2. El bot publica el post en el chat de admin y se guarda el `message_id`. Si no lo hay, el encargo pasa a `por_bot`.
3. La API pregunta si el servicio está listo (`GET /health`). Si no, pasa a `por_bot`: aún no se le ha pedido nada.
4. Guarda `llamando` **y confirma la transacción**. Solo entonces llama a `POST /relays` con `{clave, message_id, caduca}`.
5. Con respuesta `enviado`, registra el `message_id` del canal y emite `DealPostPublished` como siempre: las demás redes no cambian.
6. Con `rechazado`, pasa a `por_bot`. Con cualquier otra cosa, **anula** (más abajo).

Cada chollo deja un mensaje en el chat de admin. Si molesta, un segundo chat privado como origen. Si la API cae entre los pasos 2
y 4, puede repetirse ahí; en el canal, no.

### Estados en la API

`creado` → `llamando` → `enviado` | `dudoso` | `por_bot`; `creado` → `por_bot`; `por_bot` → `bot_enviando` → `enviado` | `fallido` | `dudoso`

- Cada paso es un `UPDATE … WHERE clave = … AND estado = <anterior>` **confirmado antes** de la acción externa. Quien no cambia
  ninguna fila no hace nada: dos procesos no pueden dar el mismo paso.
- Ningún estado vuelve atrás. Repetir el proceso con un encargo en `bot_enviando`, `enviado` o `dudoso` devuelve ese estado y
  no publica, aunque el servicio siga contestando `rechazado` a esa clave.
- Tras un reinicio: `creado` y `por_bot` continúan; `llamando` va a la anulación; `bot_enviando` pasa a `dudoso`.
- `fallido` es solo un rechazo expreso de Telegram al bot. Se reintenta por el bot, nunca por el mensajero.

### Estados en el servicio

SQLite con `clave` única: `reservado` → `enviado` | `rechazado` | `dudoso`; y `anulado`, final desde el principio.

- **Reservar** es una sola transacción (`BEGIN IMMEDIATE`): si la clave existe, devuelve su estado; si ha caducado, la guarda como
  `rechazado`; si no, la guarda como `reservado`. Solo envía quien acaba de crear la reserva, después de confirmarla.
- **Anular** (`POST /relays/{clave}/cancel`) es otra transacción sobre la misma clave: si no existe, la crea como `anulado`; si existe,
  devuelve su estado sin tocarlo. Una petición retrasada que llegue después encuentra `anulado` y no envía.
- Al arrancar, lo que siga en `reservado` pasa a `dudoso`.
- Las claves no se borran. El servicio devuelve en cada respuesta un identificador de su base de datos; la API guarda en `llamando` el que vio
  en el paso 3. Si al anular es otro (volumen perdido o restaurado), un `anulado` no demuestra nada y el encargo queda `dudoso`.
- El `random_id` se guarda para diagnosticar. Telegram rechaza los repetidos, pero no documenta durante cuánto tiempo.

### Anular antes de usar el bot

Desde `llamando`, la API repite la anulación durante un plazo corto y decide solo con la respuesta:

| Respuesta | Encargo |
|---|---|
| `anulado` o `rechazado`, de la misma base de datos | `por_bot` |
| `enviado` | `enviado`, con su `message_id` |
| `reservado` | Se está enviando: se vuelve a preguntar; al acabar el plazo, `dudoso` |
| `dudoso`, otra base de datos o sin respuesta | `dudoso` |

`dudoso` **no se publica otra vez**: se avisa al dueño, que mira el canal y lo cierra a mano como publicado o como no publicado. Es
preferible una publicación de menos que dos iguales, como ya hace `send_deal_post`.

### Una clave por publicación

- **Programaciones**: el id de la programación.
- **Panel**: la genera el navegador al abrir el formulario y la conserva hasta un resultado final. Un doble clic, un reintento tras un error o
  recargar la página envían la misma. La API la exige y la guarda con restricción única.
- **Dos claves para lo mismo** (dos pestañas, o panel y programación a la vez): índice único parcial por canal y chollo, o por canal y
  huella del texto si no hay chollo, sobre los encargos sin terminar, `dudoso` incluido. La segunda recibe un 409 con el estado de la primera.
- **Volver a publicar** un chollo ya `enviado` es legítimo, pero si salió hace poco el servidor lo rechaza salvo confirmación
  expresa («Ya se publicó hace 2 minutos. ¿Publicarlo otra vez?»). Así, un reintento con clave nueva tampoco duplica sin querer.

### Casos de fallo

| Situación | Qué se hace |
|---|---|
| Interruptor o servicio apagado antes de llamar; el post no llegó al chat de admin, o no se sabe | Bot, sin animación |
| Telegram lo rechaza (4xx), sesión revocada, cuenta limitada, `FloodWait`, petición caducada | El servicio guarda `rechazado`: bot, y aviso a operaciones |
| La petición caduca justo cuando el servicio la recibe | Reserva y anulación compiten por la misma clave: gana una y la otra ve su resultado |
| Conexión rechazada, corte o tiempo agotado tras `llamando`, en la primera llamada o en otra | Anular; sin respuesta clara, `dudoso` |
| El servicio envió, cayó antes de responder y volvió | Contesta `enviado` o `dudoso`; nunca bot |
| Telegram no responde al servicio, o da 5xx | `dudoso` |
| El proceso se repite cuando el bot ya publicó | Estado final: no se publica |
| Llega sin iconos | Se da por publicado y se avisa |

Tras un `FloodWait`, el servicio no intenta nada hasta que venza y contesta `rechazado`.

**Requisito previo en el código actual**: `TelegramBot._send_photo` (foto original) envía por URL si el envío con archivo lanza una
excepción, también un tiempo agotado en el que la foto pudo llegar. Ese camino puede duplicar por sí solo. El bot de respaldo
tiene que distinguir la entrega dudosa ahí, como ya hace con la tarjeta, antes de activar la fase 2.

**Tests que debe traer la fase 2**: un corte en cada paso del recorrido y su reinicio, anulación contra reserva simultáneas, doble clic, panel
contra programación y base de datos del servicio vacía. En todos, como mucho una publicación en el canal.

### Riesgos que acepta el dueño

- Quien acceda al NAS y a la sesión controla su cuenta. Se revoca en Ajustes > Dispositivos.
- Telegram puede limitar una cuenta personal por uso automatizado. El volumen es bajo (decenas al día), pero no hay garantía.
- Si la cuenta pierde Premium o el permiso en el canal, los posts vuelven a salir sin animación.

## Sin comprobar hasta la prueba real

- El inicio de sesión con QR y la creación del canal con la cuenta real.
- Si `drop_author` y la copia conservan los custom emoji, el formato y los enlaces, y si alguno muestra remitente. La documentación de
  [`messages.forwardMessages`](https://core.telegram.org/method/messages.forwardMessages) no lo dice.

La prueba tampoco cubre, y queda para la fase 2: mensajes **con foto** y mensajes que vienen **del chat de admin**, publicados por el bot.

Con el resultado se escribe el ADR y se construye la fase 2, o se descarta.
