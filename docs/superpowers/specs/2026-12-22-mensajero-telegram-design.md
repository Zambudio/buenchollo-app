# Mensajero de Telegram con iconos animados

Fecha: 2026-12-22. Estado: **fase 1 construida** (inicio de sesión y prueba); el servicio de la fase 2 está solo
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

| Riesgo | Decisión |
|---|---|
| La sesión da acceso a toda la cuenta | Fuera de cualquier repositorio, en carpeta dedicada con permisos solo para el usuario; si no se pueden restringir, no se inicia sesión |
| El código podría tocar otros chats | `Gateway` revisa cada petición de la prueba contra una lista cerrada: leer del origen, escribir en el destino, releer lo creado |
| Hacen falta los chats sin recorrer la lista | Se resuelven con su enlace de invitación (`messages.checkChatInvite`) o @nombre; nunca se entra en un chat |
| Escribir en el canal principal | Se rechaza por nombre y, además, cualquier destino con nombre público |
| Llegan mensajes de otros chats | `receive_updates=False`; no se guardan nombres ni teléfonos en la sesión |
| Reintentos ciegos | Telethon repite por defecto; aquí, `request_retries=0` y sin esperas automáticas. Un `FloodWait` detiene la prueba |
| Falso positivo | En Mensajes guardados cualquier cuenta puede usar custom emoji: la herramienta avisa y pide repetir en un canal privado |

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

### Recorrido

1. El bot publica el post en el chat de admin, como hoy, y obtiene su `message_id`.
2. La API crea un encargo con una **clave única por publicación** (el id de la programación o uno generado por el panel) y lo
   guarda en su BD antes de llamar.
3. Llama a `POST /relays` con `{clave, message_id, caduca}`. El servicio responde con el resultado.
4. Si salió, la API registra el `message_id` del canal y emite `DealPostPublished` como siempre: Instagram, Facebook y
   WhatsApp no cambian.

Con la publicación automática habrá un mensaje extra en el chat de admin por chollo. Si molesta, un segundo chat privado como origen.

### No publicarlo dos veces

El servicio guarda en SQLite, **antes de enviar**, `clave` (única), `random_id`, estado y `message_id`:

`reservado` → `enviado` | `rechazado` | `dudoso`

- La misma clave nunca genera otro envío: devuelve el estado guardado. Dos llamadas a la vez chocan en la clave única.
- Al arrancar, lo que siga en `reservado` pasa a `dudoso`: el proceso cayó a mitad.
- Una petición caducada se rechaza sin enviar, para que no salga después de que el bot ya lo haya publicado.
- Telegram rechaza un `random_id` repetido (`RANDOM_ID_DUPLICATE`), pero no documenta durante cuánto tiempo lo recuerda. Se
  guarda como ayuda para diagnosticar; la garantía no depende de ello.

### Si falla

La regla: **el bot solo publica cuando es seguro que el mensajero no lo ha hecho.**

| Situación | ¿Llegó? | Qué se hace |
|---|---|---|
| Servicio apagado o conexión rechazada | Seguro que no | Sale por el bot, sin animación |
| Telegram lo rechaza (4xx), sesión revocada, `FloodWait`, petición caducada | Seguro que no | Sale por el bot y se avisa al chat de operaciones |
| El post no llegó al chat de admin, o no se sabe | No hay encargo | Sale por el bot |
| La API no recibe respuesta del servicio | Dudoso | Consulta `GET /relays/{clave}` durante un plazo corto; solo si responde «rechazado» o «no existe y ya ha caducado» sale por el bot |
| El servicio no recibe respuesta de Telegram, o error 5xx | Dudoso | **No se publica otra vez.** Se avisa al dueño con el enlace del mensaje |
| Llega sin iconos | Sí | Se da por publicado y se avisa |

El caso dudoso se trata como hoy en `send_deal_post`: se da por enviado, porque es preferible una publicación de menos que dos
iguales. Mejora posible: que el servicio lea los últimos mensajes del canal principal para confirmarlo, lo que exige ampliar su
permiso de lectura a ese canal. Tras un `FloodWait`, el servicio no intenta nada hasta que venza y todo sale por el bot.

### Riesgos que acepta el dueño

- Quien acceda al NAS y a la sesión controla su cuenta. Se revoca en Ajustes > Dispositivos.
- Telegram puede limitar una cuenta personal por uso automatizado. El volumen es bajo (decenas al día), pero no hay garantía.
- Si la cuenta pierde Premium o el permiso en el canal, los posts vuelven a salir sin animación.

## Sin comprobar hasta la prueba real

- Si `drop_author` conserva los custom emoji, el formato, los enlaces y la foto. La documentación de
  [`messages.forwardMessages`](https://core.telegram.org/method/messages.forwardMessages) no lo dice.
- Si la copia los conserva, y si alguno de los dos métodos muestra remitente en un canal.
- Que el inicio de sesión y la lectura del chat de admin por enlace de invitación funcionan con la cuenta real.

Con el resultado se escribe el ADR y se construye la fase 2, o se descarta.
