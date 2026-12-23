# Tarjeta de oferta de Telegram («Simple claro»)

Imagen de 1200 × 800 que sustituye a la foto del producto en cada publicación de chollo:
foto, insignia de descuento, logo de la tienda, precio actual, precio anterior tachado,
«Ahorras X €» y el logo del canal. El título y la descripción siguen en el texto del post.
Decisión y alternativas: [ADR-021](../adr/ADR-021-tarjeta-oferta-telegram.md).

## Dónde está

| Pieza | Fichero |
|---|---|
| Composición (Pillow, función pura) | `buenchollo-api/app/modules/telegram/application/deal_card.py` |
| Decisión de la imagen de cada envío (tarjeta o foto original) | `buenchollo-api/app/modules/telegram/application/deal_photo.py` |
| Logo del canal (provisional) | `buenchollo-api/app/assets/images/logo-bctech.png` |
| Logos de tiendas | `buenchollo-api/app/assets/images/stores/<clave>.png` |
| Tipografía | `buenchollo-api/app/assets/fonts/SpaceGrotesk-latin.woff2` |
| Especificación y referencia visual | `_handoff/plantilla-telegram-oferta/` (raíz de WEB-Buenchollo) |
| Envío y clasificación de fallos (reintento, entrega dudosa, rechazo) | `buenchollo-api/app/modules/telegram/infrastructure/telegram_bot.py` |
| Tests | `app/tests/test_deal_card.py`, `test_deal_photo.py`, `test_telegram_bot_safety.py` |

## Qué envíos la llevan

Todos los de un chollo con foto: panel (`/telegram/notify`), publicaciones programadas,
republicación al canal Admin tras una bajada de precio y la copia de WhatsApp. El resumen
semanal tiene su propio collage (`weekly_collage.py`).

En los chollos automáticos la foto va debajo de la insignia, para que no la tape, y el precio anterior puede ser «PVP RECOMENDADO»
([`PUBLICACION-AUTOMATICA.md`](PUBLICACION-AUTOMATICA.md)). Son `clear_badge` y `recommended` de `DealCardData`; lo manual no los usa.

## Cuándo sale la foto original

Sin precio anterior, con anterior ≤ actual, si la foto no se descarga o no se lee, si falla
la composición, si Telegram rechaza la tarjeta o con `DEAL_CARD_ENABLED=false`. Nunca
bloquea una publicación.

Reintentos (2026-12-09), en `deal_photo.py` y `telegram_bot.py`. Descarga y envío tienen
cada uno un **plazo total real**: cada petición recibe ese plazo y ajusta su timeout
(conexión + lectura) al tiempo que quede, y no se empieza un intento con menos de 2 s de
margen. El worker de programaciones publica de uno en uno y no se queda atascado.

- **Descarga de la foto**: plazo de 15 s; hasta 2 reintentos (1 s entre intentos); cada
  petición, como mucho 5 s para conectar y 10 s de lectura. La descarga se abandona al
  llegar al plazo aunque el servidor siga mandando datos.
- **Envío de la tarjeta**: plazo de 30 s; cada petición, como mucho 5 s para conectar y
  25 s de lectura. Según el fallo:
  - **Seguro que no llegó** → se reintenta la tarjeta (hasta 2 veces, dentro del plazo):
    no se pudo conectar (`ConnectTimeout`, DNS, conexión rechazada) y 429 con un
    `retry_after` de hasta 10 s. La conexión reiniciada (`ConnectionResetError`) o rota
    (`BrokenPipeError`), como el fallo real del 2026-12-09, también se reintenta:
    `RESET_IS_RETRYABLE = True` en `telegram_bot.py`, único sitio donde se decide
    (decisión de Pedro del 2026-12-09; con `False` pasaría a entrega dudosa y ese chollo
    no se publicaría).
  - **Entrega dudosa** → se da por enviada, sin reintento ni foto original, para no
    duplicar el post: tiempo de lectura agotado, respuesta cortada, cierre sin respuesta,
    5xx y cualquier error de transporte desconocido.
  - **Rechazo explícito** → foto original: 4xx (p. ej. `PHOTO_INVALID_DIMENSIONS`), 429
    con una espera de más de 10 s, reintentos agotados o plazo agotado.

Cada post que **debía** llevar tarjeta (había rebaja) y sale con la foto original deja un
único `warning` en el log («Post publicado con la foto original en vez de la tarjeta: …»)
con el motivo; los pasos intermedios (reintentos, cada descarga fallida, foto rechazada o
demasiado grande) van como `info`. No se avisa por Telegram: el canal Admin es el canal
público de chollos (allí salen las publicaciones programadas), así que un aviso técnico lo
verían los suscriptores. Se probó y se retiró en el mismo PR #173.

### Diagnóstico: un chollo salió con el formato antiguo

Formato antiguo = foto simple del producto y, en el texto, «💶 Precio … (antes …)» y
«💰 Ahorro …». Si había rebaja, es que no salió la tarjeta:

1. Logs del contenedor que publicó (`buenchollo-scheduler` para las programadas,
   `buenchollo-api` para el panel), alrededor de la hora del post (están en UTC):
   `Post publicado con la foto original en vez de la tarjeta: <motivo>` dice por qué.
   Los `info` anteriores muestran los reintentos.
2. Frecuencia, en la BD: publicaciones con `text ~ 'Precio:'` y `previous_price > price`
   en `telegram_publications` (sin rebaja, la foto original es lo esperado).
3. Para corregir el post, se vuelve a publicar desde el panel.

Incidente que motivó los reintentos (2026-12-09): [`PROJECT_STATUS.md`](../../PROJECT_STATUS.md)
(entrada del 2026-12-09).

## Texto del post: sin precio ni ahorro (2026-11-23)

La tarjeta ya muestra el precio, el anterior y el ahorro, así que el texto no repite las
líneas «💶 Precio …» y «💰 Ahorro …»:

- **Plantilla** (`TelegramPostGenerator.generate_text`): no las escribe cuando la tarjeta
  las va a mostrar (`card_shows_price`: hay rebaja y `DEAL_CARD_ENABLED`). Sin rebaja
  (sin tarjeta) sí las escribe.
- **Al enviar** (`deal_photo.send_deal_post`): con tarjeta se quitan siempre, aunque el
  texto sea antiguo o se escribiera a mano; si al final sale la foto original, se añaden
  tras el título si faltan (`with_price_lines`): ningún post sale sin precio. Se registra
  el texto que salió de verdad, y la copia de WhatsApp lleva el mismo criterio.
- **Republicación**: un texto sin línea de precio se reutiliza tal cual (solo se corrige la
  fecha de fin); el precio nuevo va en la tarjeta.
- Los chollos programados antes del cambio se limpiaron en la BD el 2026-11-23.

## Datos

- **Panel**: la web envía `current_price`, `previous_price`, `discount_percentage` y
  `store_name` (lo que muestra el post). Si el panel no los manda (versión antigua), se
  toman del chollo guardado (`deal_id`). Un «antes» vacío en el panel nunca se completa con
  el del chollo: la imagen enseñaría una rebaja que el post no tiene.
- **Programadas**: precio verificado de la programación (`offer_price`, `regular_price`,
  `discount_percentage`) y tienda del chollo.
- **Republicación**: precios y tienda del chollo tras la revisión diaria.
- Formato español (`99`, `264,99`, `1.299`); el porcentaje y el ahorro se calculan si no
  vienen. La parte entera del precio cambia de tamaño según sus cifras (1 → 210 px,
  2 → 180, 3 → 140, 4 o más → 104) y nunca se sale de la columna.

## Ajustes sobre la especificación (pedidos por Pedro, 2026-11-23)

- Logo del canal a 340 px de ancho (260 en la especificación).
- «Ahorras X €» a 40 px con relleno 18/28 (34 y 16/24); se reduce si un importe largo no cabe.
- Logo de la tienda en la pastilla en lugar del punto y el nombre (si hay logo).
- Logo de la tienda hasta 260 × 56 px (la pastilla crece si hace falta).
- Precio anterior: números `#334155` y raya roja fina semitransparente (`#dc2626` al 75 %, 3 px) en lugar de la raya gris de 4 px, que tapaba los números.

## ⚠️ Al añadir una tienda nueva

Cuando se active una tienda (Awin, Tradedoubler o cualquier otra), revisa sus publicaciones:

1. **Logo**: guarda `app/assets/images/stores/<clave>.png`, PNG con fondo transparente y al
   menos 400 px de ancho. La clave es el nombre de la tienda en `stores.name`, en
   minúsculas, sin espacios, signos ni acentos (`deal_card.store_key`): «El Corte Inglés» →
   `elcorteingles.png`. Sin logo sale el punto de color y el nombre: funciona, pero se ve peor.
2. **Color**: si no tiene logo, añade su color a `STORE_COLORS` en `deal_card.py` (si no, gris).
3. **Icono del enlace (🛒)**: su emoji premium en `STORE_LINK_ICONS` (ver
   [`TELEGRAM-EMOJIS.md`](TELEGRAM-EMOJIS.md)); si no, sale el genérico.
4. **Fotos**: comprueba que su CDN deja descargar las fotos desde la API (Coolmod necesitaba
   cookies). Si no, sus posts saldrán con la foto original enviada por URL.
5. **Prueba**: publica un chollo de esa tienda en el canal Admin y mira la tarjeta en el móvil.

## Cambiar el logo del canal

Sustituye `app/assets/images/logo-bctech.png` por el original (PNG transparente, mismo
nombre) y reinicia la API y el scheduler. Se escala a 340 px de ancho.
