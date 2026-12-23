# 🧾 10 · Deuda técnica

> **TL;DR** · Registro vivo de lo que falta o conviene mejorar **ahora mismo**.
> Solo items **abiertos**: cuando uno se cierra, se elimina de aquí (el histórico
> resuelto vive en [`PROJECT_STATUS.md`](../../PROJECT_STATUS.md)). Para consultar las decisiones de arquitectura, ver [`docs/adr/`](../adr/00-index.md).

Última revisión: **2026-12-24** (PR #232: nueva TD-106). Anterior: **2026-12-23** (TD-96 cerrada: las manuales van al canal principal; nuevas TD-104 y TD-105; TD-102 y TD-103 cerradas; PR #204, mensajero de Telegram: TD-84 cerrada y nuevas TD-94, TD-97, TD-98 y TD-100; TD-93, fechas de modificación; TD-92 cerrada; PR #188, publicación automática de chollos: TD-56 cerrada, y nuevas TD-84 y TD-85; PR #197 desplegada: TD-75 cerrada y nuevas TD-87 a TD-89; recortes del blog desplegados: se cierra TD-77 y se abren TD-82 y TD-83). Anterior: **2026-12-22** (TD-75, TD-76 y TD-78). Anterior: **2026-12-13** (transferencia de Supabase: TD-74). Anterior: **2026-12-10** (scheduler colgado: TD-72 y TD-73). Anterior: **2026-12-06** (categorías en «pasillos»: TD-68 a TD-71; TD-71 cerrada el mismo día). Anterior: **2026-11-18** (auditoría técnica: lo corregido se cierra en `PROJECT_STATUS.md` y en el § 9 de [`12-auditoria-tecnica-2026-11.md`](12-auditoria-tecnica-2026-11.md); lo pendiente entra aquí como TD-52 a TD-62). Anteriores: catálogo permanente, Fase 1: TD-39 a TD-45; chollos de usuarios: TD-24 a TD-35; entorno local: TD-36 a TD-38.

---

## 🔴 Alta — secretos de infraestructura

- **TD-21 — Rotar y verificar el token de Cloudflare Tunnel.** La guía operativa
  registra que `TUNNEL_TOKEN` quedó visible en una conversación y no contiene
  evidencia posterior de rotación. Revocar el token anterior desde Cloudflare
  Zero Trust, generar otro, actualizar únicamente el `.env` del NAS y reiniciar
  el servicio recreándolo con `docker compose up -d --force-recreate cloudflared`
  (un `docker restart` no recarga `env_file`); después comprobar
  `https://api.buenchollotech.com/health` y dejar
  fecha/evidencia en `docs/guides/Cloudflare.md`. No copiar el valor nuevo a Git,
  documentación, logs ni chat.

## 🔴 Alta — requieren al propietario (auditoría 2026-11-18)

- **TD-52 — Copia de seguridad fuera del NAS.** El servicio `db-backup` hace un `pg_dump`
  validado cada 3 días con 30 días de retención, pero en el propio NAS: si se pierde el NAS, se
  pierden las copias y el `.env` (todas las credenciales). Decidir destino externo (Synology
  Hyper Backup de `buenchollo-api/backups/` y de una copia cifrada del `.env`) y, si se
  quiere RPO menor de 3 días, un plan de Supabase con backups gestionados o PITR. Ver
  `docs/guides/BACKUP-RESTORE.md`.
- **TD-53 — Alta en Google Search Console y Bing Webmaster Tools.** Verificar el dominio por
  DNS en Cloudflare, enviar `/sitemap.xml`, revisar el informe de páginas no indexadas tras
  el despliegue SEO y activar *Crawler Hints* (IndexNow). Ver `13-seo.md` § 5.

- **TD-74 — Vigilar la transferencia de Supabase antes del 2027-01-12.** Ese día acaba el periodo
  de gracia y no se repite. Mirar *Usage → Egress* en el panel de la organización unos días
  después de las optimizaciones del 2026-12-13: con los dos proyectos debe quedar por debajo de
  ~150 MB/día (5 GB al mes). Si no, siguiente paso acordado con el propietario: mover la base de
  datos al NAS. La publicación automática (PR #188) sumará hasta ~26 MB/día cuando se encienda: volver a mirar entonces. Ver [ADR-028](../adr/ADR-028-presupuesto-transferencia-supabase.md).

## 🟠 Media — auditoría técnica 2026-11-18 (pendiente)

- **TD-54 — Transacciones confirmadas en varios sitios (AUD-11).** `get_db`, algunos routers
  (`submissions`, `scheduled_tasks`) y repositorios (`catalog/top_repository`,
  `affiliates/repository`) hacen `commit()`; el de `get_db` ocurre tras enviar la respuesta.
  Unificar la unidad de trabajo antes de responder y prohibir `commit()` en repositorios.
- **TD-55 — `GET /deals/{slug}` devuelve borradores y programados (AUD-12)** y campos internos
  (`import_snapshot`, `price_reference_evidence`). La ficha pública ya los marca `noindex`,
  pero la API los sirve a quien adivine el slug. Requiere mover la vista previa de borradores
  del admin a un endpoint de admin antes de filtrar el público.
- **TD-57 — Frontend: bundle inicial de 776 kB y componentes grandes (AUD-17, AUD-18).**
  Analizar el chunk inicial y separar por ruta; extraer hooks y subcomponentes de
  `chollo.$slug.tsx`, `RecommendedAlertsBlock`, `TelegramPanel`, `admin.chollos.tsx` y
  `ScheduledDealsCalendar`; un único patrón de carga de datos (TanStack Query).
- **TD-58 — Accesibilidad (AUD-19).** Lightbox de la ficha y panel de Telegram con diálogos
  hechos a mano (sin foco ni Escape); ≈ 80 controles sin etiqueta asociada; textos de 10 px.
- **TD-59 — Huecos de test (AUD-22).** Tests de contrato con respuestas grabadas de Amazon y
  OmniRoute; tests propios de `notifications`; un E2E de humo contra la API real.
- **TD-60 — Versión desplegada visible y latido del scheduler (AUD-04, AUD-23).** `/health` no
  dice qué commit corre y nada avisa si el scheduler deja de ejecutar jobs (el monitor de
  GitHub Actions solo comprueba web y API).
- **TD-61 — Despliegue por imagen versionada (AUD-02).** Complementa TD-31: construir la imagen
  con el código dentro y una etiqueta por versión, para tener rollback real.

## 🟡 Baja — auditoría técnica 2026-11-18 (higiene)

- **TD-62 — Menores de la auditoría.** Utilidades repetidas (formato de precio, slug,
  paginación, `amazon.es/dp/…`); tres pilas HTTP (`requests`, `httpx`, `urllib`, relacionado
  con TD-25); `DealCreate`/`DealUpdate` con 28 campos duplicados; funciones de complejidad
  alta en afiliación y analítica; fugas de capas puntuales (router de Telegram con lógica de
  publicación); clientes con estado creados por petición; `selectinload` en relaciones
  muchos-a-uno; `avatar_url` sin lista de hosts; `X-Request-Id` sin límite; IDs no UUID que
  dan 500; `ilike` sin escapar; correo del destinatario en logs INFO; `cloudflared` recibe
  todo el `.env`; logos de marca enlazados desde Wikimedia; tipos de la API escritos a mano;
  componentes de `components/ui` sin uso. Detalle en el § 5.3 del informe de auditoría.

## 🟡 Baja — responsive (2026-11-21)

- **TD-63 — Cabecera desborda a 320 px con sesión iniciada.** En pantallas de 320 px
  (móviles muy estrechos) y con sesión iniciada, la fila derecha de la cabecera
  (`components/layout/Header.tsx`: publicar, notificaciones, avatar y menú) no cabe y
  produce unos 30 px de desplazamiento lateral en toda la web. A 360 px o más no ocurre.
  Detectado al corregir el desborde de la ficha del chollo (2026-11-21).
- **TD-64 — Icono de Samsung (dos emojis) y de WhatsApp sin usar en los posts.** Los
  `custom_emoji_id` están guardados (`SAMSUNG_LINK_ICON_PARTS`, `WHATSAPP_ICON` en
  `telegram/application/post_generator.py`). Samsung necesita que el post escriba dos
  emojis base en el enlace y que `build_entities` asigne las dos mitades; hasta entonces usa
  el genérico. WhatsApp espera a decidir cómo se enlaza el Canal desde los posts. Detalle en
  `docs/guides/TELEGRAM-EMOJIS.md` (2026-11-22).

- **TD-65 — Historias de Instagram.** Solo se publica en el feed. Las historias (p. ej. «Los chollos de la
  semana») necesitan una imagen 9:16 propia y otro tipo de contenedor (`media_type=STORIES`). Pendiente de
  producto (2026-11-24).
- **TD-66 — Cuenta de Meta en modo desarrollo y porfolio sin verificar.** Basta para publicar en @buenchollotech;
  si se quisiera publicar en cuentas ajenas haría falta la revisión de Meta y verificar el porfolio
  «Buenchollotech». El token de usuario del sistema no caduca: si se revoca, llega un `AdminAlert` y se regenera
  como indica `docs/guides/INSTAGRAM.md` (2026-11-24).
- **TD-67 — Los tests leen el `.env` real.** `Settings` carga `buenchollo-api/.env`, que en el share es el de
  producción: un test que construya `Settings()` sin fijar un valor hereda el de prod (p. ej. `INSTAGRAM_*`,
  `APP_ENV`; por eso fallan en local `test_config_cors.py::test_asterisco` y `test_robots_txt`). Los tests de
  Instagram fijan sus valores; lo correcto sería un `env_file` vacío en tests (2026-11-24).

## 🟡 Baja — dependencias (2026-11-18)

- **TD-51 — Motor «OmniRoute» (solo gratuitos) poco fiable para el copy de Telegram.**
  `OpenAICompatibleLLMClient` da 3,5 s a cada modelo gratuito antes de pasar al siguiente
  (ADR-013, pensado para fallar rápido). Escribir 2-3 líneas suele tardar más y, sin
  fallback a OpenAI en ese modo, `POST /v1/telegram/generate` acaba usando la descripción
  corta (el panel lo avisa). «Automático» y «OpenAI» funcionan. Opciones: un timeout por
  tipo de tarea en el cliente o recomendar «Automático» por defecto en ese botón.

## 🟡 Baja — categorías en «pasillos» (ADR-026, 2026-12-06)

- **TD-68 — Imágenes de Coolmod enlazadas desde su web.** Las fotos de los chollos de
  Coolmod (Awin) se sirven desde `www.coolmod.com`, cuya protección anti-bots responde con
  un 307 que fija una cookie de terceros. Lighthouse baja *Best Practices* a 75 en las
  páginas que muestran una (p. ej. `/categorias` con la vitrina de Componentes PC) y el
  visitante recibe esa cookie. Ya ocurría en la portada y las fichas. Solución: al importar
  o publicar, guardar la imagen en Storage (como las de Telegram) y usar esa URL.
- **TD-69 — Portadas de Amazon sustituidas no se borran de Storage.** Cuando una categoría
  sin chollos recibe portada de Amazon (`deal-images/categories/`) y después la sustituye
  la de un chollo, el fichero anterior queda huérfano. Volumen pequeño (solo categorías que
  nunca tuvieron chollos); limpiar a mano o al sustituir.
- **TD-70 — El límite de 1 búsqueda/s de Amazon es por proceso.** El refresco de portadas
  espera `AMAZON_PAUSE_SECONDS` (1,2 s) entre búsquedas, pero esa pausa vive en cada proceso:
  el job horario corre en `buenchollo-scheduler` y «Actualizar portadas» del panel en
  `buenchollo-api`. Si coinciden, juntos pueden superar el 1 TPS de la Creators API y recibir
  429 (las categorías afectadas quedan en `still_missing` hasta el siguiente refresco; no se
  pierde nada). Riesgo bajo: solo buscan en Amazon las categorías que nunca tuvieron foto.
  Opciones: un `pg_advisory_lock` alrededor del refresco o que el panel solo encole el job
  del scheduler. Detectado en la revisión de Codex del PR #144.

## 🟠 Media — excepción en la auditoría de dependencias (2026-12-22)

- **TD-76 — Excepción de Pillow en `pip-audit`, revisar el 2027-01-15** (o antes, si Pillow publica la corrección).
  `GHSA-rr9w-vmjp-9cg9` (CVE-2026-137940, moderada, publicada el 2026-12-22) afecta a Pillow 13.0.0, la última
  versión, y a la división y el módulo de `ImageMath`. Ni la API ni sus dependencias, ni `buenchollo-rembg`, lo usan
  (comprobado en los contenedores). El propietario autorizó ignorar solo ese aviso en `.github/workflows/ci.yml`.
  Cuando haya versión corregida: subir Pillow y quitar `--ignore-vuln`.

## 🟢 Baja — cliente de IA (revisión de la PR #197, 2026-12-23)

- **TD-87 — Respaldos gratuitos por defecto ya retirados.** `gemini-2.0-flash`, `llama-3.3-70b-versatile` y `deepseek-chat`, en
  `config.py` (`ai_fallback_models`) y `.env.example`. Un entorno sin `AI_FALLBACK_MODELS` gasta en ellos dos intentos antes de llegar a
  OpenAI. No afecta a producción: el NAS define otros tres. Poner modelos vigentes en los dos sitios.
- **TD-88 — Se aceptan textos cortados.** `_accept` (`llm_client.py`) no mira `finish_reason`: si la respuesta se corta por el límite de
  tokens, el texto a medias se da por bueno. Un JSON cortado sí se rechaza. Tratar `length` como respuesta no válida.
- **TD-89 — OpenAI como motor directo, con solo 3,5 s.** Con `AI_BASE_URL` vacío se usa el límite pensado para los modelos gratuitos, y
  una ficha tarda 2,7 s de media. Además hay que vaciar `AI_MODEL`, o se pide a OpenAI un modelo `omniroute/…`; la guía de configuración no
  lo dice. Producción no usa ese modo.

## 🟢 Baja — buscar en otras tiendas (2026-12-23)

- **TD-99 — Límites conocidos de «Buscar en otras tiendas».** Ninguno enseña un precio equivocado:
  - Los lotes («7800X3D + placa») salen con su título, y también algún accesorio de marca poco conocida que no diga qué es.
  - La consola solo va delante si el título empieza por su nombre y cuesta 150 € o más (`is_console`). Si la tienda no la tiene, salen
    sus juegos y mandos.
  - Con más de 2.000 artículos que no valen por delante, una búsqueda no llega al que sí vale: es el tope de lecturas. La pantalla lo dice.
  - El orden de las genéricas falla en casos sueltos: un cargador llamado «Portátil y Móvil Tipo C» sale como portátil, y las lavadoras de
    juguete o de camping, por baratas, van delante. «xbox» sigue enseñando antes mandos que consolas.
    «ordenador» en Carrefour empieza por accesorios titulados «Ordenadores…». «intel» puede empezar por algo «Inteligente», y «coolmod», por
    un lote, porque sus artículos no llevan la marca en el título.
    En Carrefour, «playstation» empieza por una estación de recarga y juegos, y «roomba», por una batería: también son nombres de marca.
  - Quien busca un juego de consola («mario kart 8 switch») ve antes la consola.
  - Un envío que la tienda no indica cuenta como 0 al ordenar, y los 12 artículos de cada tienda se eligen por precio sin envío.
  - Los avisos «Disponible» y el precio son los del catálogo diario. En Carrefour, 2 de 14 fichas miradas estaban agotadas, y
    el 2026-12-23 una lavadora costaba 35 € más en su web. En Coolmod, cuyo catálogo era del día anterior, un Galaxy S26 costaba 23 € más.
  - Un enlace firmado se puede reenviar 30 veces por minuto e IP durante dos días: solo infla el recuento de clics.
  - Con unas 8 publicaciones a la vez, las últimas llamarían juntas a Amazon, porque el turno espera 5 s como mucho
    (`amazon_pace.py`).
  - Dos IP pueden gastar las 150 búsquedas del día (el límite por IP es por proceso). Las publicaciones no lo notan.
  - En la primera visita desde el móvil, el aviso de cookies tapa el botón hasta que se cierra o se baja la página.
  - Coolmod puede salir «Agotado» y tener ya existencias, o al revés: el dato es el del catálogo del día.

## 🟢 Baja — publicación automática y envíos a Telegram (2026-12-23)

- **TD-85 — Una automática que no se puede cerrar para el publicador.** Si tras una caída a mitad de envío sus datos no se pueden
  aplicar a la ficha, sigue contando como pendiente (`has_pending_auto`) y no se puede editar ni borrar desde el panel. Avisa una
  vez en Admin, pero hay que arreglarla en la base de datos. Solo se ha visto forzándolo. Falta explicar en la guía cómo hacerlo.

- **TD-90 — La regla de «casi iguales» depende de la ficha.** El tipo sale de la subcategoría de la web y la marca, del texto de la
  ficha: un producto mal clasificado, o una submarca que no esté en `_SAME_HOUSE` (`domain/similar.py`), se escapa. De 849 chollos
  publicados en 60 días, 22 no tienen marca. Si se repite en la práctica, ampliar esa lista.
- **TD-91 — «Próximos candidatos» enseña la cola por puntuación**, con variantes y casi iguales, no el orden en que saldrán.
- **TD-94 — Nadie avisa si los iconos animados se pierden por algo que no sea la sesión** (servicio parado, sin Premium, cuenta limitada 24 h).
  Los chollos salen igual por el bot y el motivo queda en el log. Se dejó así porque el dueño pidió avisos solo por la sesión y por lo que no
  sale. Si molesta, un aviso tras varias horas seguidas sin animación.
- **TD-98 — `cloudflared` y `db-backup` cargan el `.env` entero**, también `TELEGRAM_RELAY_TOKEN`, que con acceso a la red interna deja publicar en
  el canal. Ya pasaba con las demás claves. Es un cambio del compose de producción: hacerlo aparte, dando a cada uno solo sus variables.
- **TD-100 — El número de mensaje de un envío resuelto más tarde no llega a `telegram_publications`**, solo a `telegram_relays`. Y si alguien copia a
  mano el mismo texto en el canal, puede apuntarse el suyo. Hoy nada lee ese número: hacerlo cuando haga falta.
- **TD-104 — Una programación con la web pendiente no actualiza el precio.** Con 70 € en la ficha y 76 € en Amazon sale a 70 € (`publication_worker.py`,
  condición `web_ready`). Ya pasaba, pero ahora puede ir directa al canal principal. Hasta un 10 % más caro: por encima se cancela.
- **TD-105 — Detalles del panel de Telegram** (revisión de la PR #230): los 1024 caracteres se cuentan en UTF-16, así que un texto al límite con muchos
  emojis puede bloquearse de más, y uno de 950 a 1024 puede pasarse si falla la tarjeta y hay que añadir el precio; publicar un `link.amazon` sin ficha
  guardada no reconoce el producto al evitar repeticiones. La manual más larga tiene 495 caracteres.
- **TD-106 — Descuento mínimo del 10 %: detalles que quedan** (PR #232). La decisión de publicar es correcta; lo que falla es el número que se enseña o la ficha.
  - Con un 9,5 % exacto la tarjeta puede enseñar «-9 %»: pinta el porcentaje que manda la web (`format.ts`) o el guardado, que puede ser el que informa
    Amazon. Arreglo: usar siempre `shown_discount` y redondear igual en la web.
  - Un automático cuyo descuento cae justo en ,5 al recalcularlo puede enseñar un punto más que antes.
  - Si se cancela el relanzamiento de un chollo ya publicado, su ficha sigue activa en la web, aunque no llegue al 10 %.
- **TD-97 — La imagen base del mensajero está fijada por huella** y no recibe parches sola. Revisarla al actualizar Telethon.

## 🟢 Baja — quitafondos del blog (2026-12-23)

- **TD-82 — Una foto que hiciera fallar siempre al quitafondos bloquearía la cola.** Todo fallo cuenta como caída general: la pasada se
  para y la siguiente vuelve a la misma carpeta, gastando IA cada vez. No se conoce ninguna foto que lo provoque. El aviso ya dice la
  carpeta y la foto; faltaría dejarla en borrador tras varios fallos seguidos con la prueba inicial correcta.
- **TD-83 — Hilo gris en las esquinas de la tarjeta clara, en tema claro.** El color se atenúa con la transparencia para que el recorte no
  deje un hilo blanco sobre la web oscura; en la tarjeta, sobre fondo claro, se ve una línea gris muy fina en las esquinas. En tema oscuro
  no se nota. Afecta a QNAP TS-233, Deco BE65 y Thunrlge. Arreglo: no atenuar el color en `_framed` ni en el lienzo cuando es una tarjeta.

## 🟢 Baja — descarte de libros en el publicador del blog (2026-12-22)

- **TD-78 — Dos mejoras opcionales de la revisión de la PR #189.**
  (a) Los nombres de grupo de `_NOT_A_DEVICE` (`amazon_catalog.py`) son textos de amazon.es en español. Los nueve se vieron en
  búsquedas reales el 2026-12-22 (tabla en la PR), pero nada avisa si Amazon los cambia: ese contenido dejaría de descartarse.
  (b) Un artículo sobre software o tarjetas regalo se quedaría en borrador, con aviso, porque sus productos se descartan. No
  hay ninguno en la cola; falta decirlo en la guía.

## 🟢 Baja — fechas de modificación (2026-12-23)

- **TD-93 — La revisión de precios cambia la fecha de modificación de las fichas** (vista al arreglar las fechas del blog). Escribe
  `last_price_check_at` en cada ficha y eso cambia `deals.updated_at`, aunque el precio sea el mismo. El sitemap da esa fecha como última
  modificación de casi todas las fichas y de sus categorías.

## 🟢 Baja — publicación automática y quitafondos (2026-12-23, revisión de la PR #209)

- **TD-101 — «ANTES» no mira quién vendía ni cuándo.** Un `LIST_PRICE` pasa a «ANTES» si nuestro historial vio ese precio o uno mayor, aunque
  fuese un solo día, hace meses o de otro vendedor. `price_history` no guarda el vendedor, así que exigirlo pide una migración, y poner un
  límite de antigüedad es decisión del dueño.

## 🟢 Baja — buscador (2026-12-23)

- **TD-86 — Búsquedas que todavía no encuentran un producto que existe** (revisión de la PR #191). Cuentan como demanda sin serlo.
  (a) Capacidad sin unidad: «pendrive 64» no encuentra «64GB» ni «ram 16» «16GB», para no confundir un iPhone 16 con 16 GB. Se podría
  probar como capacidad si no hay otro resultado. (b) Palabras que el título separa: «wifi» / «Wi-Fi», «tplink» / «TP-Link»,
  «usbc» / «USB-C», «m2» / «M.2». (c) «16 gigas» no equivale a «16GB».

## 🟠 Media — redes de afiliación (Awin / Tradedoubler, 2026-11-08)

- **TD-46 — Integración Awin/Tradedoubler sin validar en vivo.** En producción desde
  2026-11-08 (PR #78) con credenciales configuradas, pero sin ningún programa aprobado
  (Awin `pending`, Tradedoubler sin feeds). Parser probado solo con fixtures. Falta:
  aprobación de las tiendas y contrastar con datos reales las columnas del feed Awin, la
  respuesta de la Products API (`offers`, `priceHistory`, `productImage`) y la zona horaria
  de `last_updated`. Procedimiento: `docs/guides/AFFILIATE-ACTIVATION-RUNBOOK.md`.
  **2026-11-21: Awin validado en vivo con Coolmod** (feed CSV de 12.995 filas sin errores:
  título, precio, envío, stock, marca, EAN, imagen y categoría bien leídos; el feed no trae
  PVP). Queda Tradedoubler (MediaMarkt sigue sin feeds) para cerrarla.
- **TD-47 — Deeplink de Tradedoubler sin ficha no documentado públicamente.** Solo se usa
  si el propietario lo confirma por programa («Deeplink verificado»).
- **TD-48 — Programar publicaciones exige ASIN.** Los chollos de redes no se pueden
  programar todavía (`scheduled_deals`); se publican a mano tras revisar.
- **TD-49 — Catálogo local de feeds sin purga por desuso.** Una sincronización sustituye
  la generación anterior, pero un feed deseleccionado conserva sus filas hasta borrarlo.
  Añadir borrado al deseleccionar o a los N días según las condiciones de cada programa.

## 🟠 Media — catálogo permanente (Fase 1, 2026-11-06)

- **TD-41 — La ejecución manual de `price_check` es una petición HTTP síncrona.** Vista
  previa y «Aplicar» consultan Amazon dentro de la petición (≈ 1 s por cada 10 productos:
  ~18 s con 157). Con más de ~900 productos superaría los 100 s de Cloudflare (524). Ya no
  retiene conexión de BD durante la consulta ni puede solaparse con el worker. Proponer para
  Fase 3: ejecución en segundo plano (202 + estado del run), cadencia por prioridad (ofertas
  activas a diario, catálogo frío cada 3 días) y control del cupo diario de la Creators API,
  que depende de las ventas.
- **TD-39 — Precio de más de 24 h en las tarjetas si Amazon falla varios días.** La ficha
  avisa («Precio de hace N días: puede haber cambiado») y la de un chollo sin oferta oculta
  el precio, pero portada, listados y búsqueda siguen mostrando el último precio conocido.
  Con la revisión diaria solo ocurre si Amazon falla de forma prolongada. Opción: ocultar o
  marcar el precio en tarjetas cuando `last_price_check_at` supere 24 h.
- **TD-42 — Las alertas de usuario no vuelven a avisar de un chollo reactivado.**
  `AlertMatcher` deduplica por (alerta, deal) para siempre: quien ya recibió ese chollo no
  recibe su vuelta. Decidido así por prudencia; revisar con las alertas de precio de Fase 3.
- **TD-43 — Volver a dar de alta desde el panel un producto sin ASIN crea otro chollo.**
  El panel solo reconoce el producto por `external_id`; las propuestas sí buscan también
  por URL canónica y reactivan el existente. Unificar la búsqueda en `DealService`.
- **TD-44 — Menores de la revisión final del catálogo permanente.** (1) Un producto que
  entra y sale de stock a diario se reactiva cada día y sube a «Últimos» (el aviso a Admin
  sí está limitado a 1 cada 7 días). (2) Sin credenciales de Amazon todos los lotes fallan
  y aun así el run queda `completed`: registrar cuántos lotes fallaron o marcarlo fallido.
  (3) Revivir un chollo caducado como `scheduled` oculta su ficha indexada hasta la hora
  programada. (4) Sin savepoint por listing: un error de BD en uno revierte la revisión
  entera. (5) `started_at` y `finished_at` del run son el mismo instante (previo).
- **TD-45 — Menores del registro de publicaciones de Telegram.** (1) La corrección de
  precio solo cambia la primera línea 💶 y la primera «⚠️ Finaliza el» (un texto editado con
  dos líneas de precio o «⚠» sin selector de variante queda a medias) y no añade la fecha de
  fin si la publicación original no la tenía. (2) El panel registra los precios del chollo
  guardado, no los del texto editado si el formulario estaba sin guardar. (3) El panel no
  descarta respuestas tardías al cargar la última publicación. (4) El flujo rápido heredado
  (`/telegram/notify` sin `text`) no se registra ni pasa por el mensajero; no lo usa el frontend. (5) Reenviar a mano
  desde el canal Admin al oficial no queda registrado.
- **TD-40 — Columnas `restored_at`/`restored_deal_id` sin uso** en
  `scheduled_task_run_items` desde que no hay nada que restaurar. Se conservaron para no
  tocar el histórico; eliminarlas en una migración posterior cuando deje de importar.

## 🟠 Media — chollos de usuarios (cierre 2026-11-04)

- **TD-24 — Imágenes huérfanas en `deal-images/submissions/`.** Una imagen subida y
  nunca enviada en una propuesta (usuario que abandona el formulario) o las de una
  cuenta eliminada no se borran. Falta una tarea programada (ADR-012) que borre objetos
  sin referencia en `deal_submissions.images` / `deals.images` con antigüedad suficiente.

- **TD-25 — Ventana de DNS rebinding en los fetchers de URL externas.** `core/ssrf.py`
  resuelve el host y valida la IP, pero `httpx`/`requests`/`urllib` vuelven a resolverlo
  al conectar; un DNS malicioso podría responder distinto la segunda vez. Afecta al
  fetcher de imágenes de propuestas, a la pre-descarga de imágenes para Telegram y a la
  resolución de acortadores de Amazon (esta última acotada por la allowlist de hosts).
  Mitigación: conectar a la IP ya validada (con `Host`/SNI del original) o transporte
  con resolver propio.

- **TD-28 — Rate limit con almacenamiento en memoria por worker.** `slowapi`/`limits`
  sin Redis: con 2 workers los límites efectivos se duplican y se reinician al reiniciar
  el contenedor. Aceptable hoy (un solo proceso por servicio); revisar al escalar.

- **TD-29 — Cuota de propuestas "comprobar y luego insertar" no atómica.** Dos
  peticiones simultáneas del mismo usuario pueden pasar el límite de pendientes/día; solo
  los índices únicos parciales (mismo producto) lo acotan. Impacto bajo, con rate limit
  por usuario delante.

- **TD-30 — Sin reintento si falla el correo al usuario.** El notificador de propuestas
  solo registra el fallo; el usuario conserva la notificación in-app.

- **TD-31 — El runtime del NAS depende de la copia de trabajo de desarrollo.** Los
  contenedores montan `.:/app` y el NAS ve la misma carpeta que la unidad mapeada de desarrollo: la rama activa al
  reiniciar o reconstruir es lo que ejecuta producción. Trabajar en `develop` cambia en
  silencio lo que correría tras un reinicio (a 2026-11-04 la API se caería: sin `Pillow` en
  la imagen y, al volver a `main`, Alembic no encuentra la revisión). Proponer desplegar
  desde un checkout o tag separado en el NAS, o copiar el código a la imagen en lugar de
  montarlo. Mientras tanto, ver el aviso en `08-deployment.md`.

- **TD-32 — Duplicación menor de lógica.** El cálculo de `canonical_url` está duplicado entre
  `DealService._canonical_url_for` (`deal_service.py`) y `compute_canonical`
  (`scripts/backfill_canonical_urls.py`). (La limpieza de la URL de Supabase ya está
  centralizada en `Settings.supabase_base_url` desde 2026-11-07.)

- **TD-33 — `external_id` no Amazon en mayúsculas al aprobar.** Puede no detectar un
  duplicado con SKU en minúsculas (`canonical_url` sí lo detecta).

- **TD-34 — Acortadores sin resolver.** `amzn.asia` y `amzn.com` no se resuelven (los
  acortadores genéricos se rechazan; los de Amazon `amzn.to`/`amzn.eu`/`a.co`/`link.amazon`
  sí se resuelven).

- **TD-35 — Menores de la revisión.** `previously_published` pasa a verdadero para
  aprobadas cuya ficha ya expiró; las peticiones sin autenticar a los endpoints de
  propuestas se rechazan con 401 antes de que cuente el límite por usuario (aceptable: el
  JWT se verifica en local).

- **TD-36 — `supabase/migrations/*.sql` no describe el esquema real de producción.**
  Detectado al montar el entorno local (2026-11-04): en producción los enums
  (`deal_status`, `app_role`, …) son `text`, `deals.images` es `jsonb`, varias columnas
  son nullable y no existen los triggers/funciones de esas migraciones (contadores,
  `process_deal_statuses`, pg_cron). Reproducir esas migraciones da otro esquema. El
  entorno local usa `pg_dump --schema-only` de producción (ver `docs/guides/LOCAL-ENV.md`).
  Proponer: generar una migración *baseline* SQL a partir del volcado real y archivar las
  antiguas, para que un proyecto Supabase nuevo salga igual que producción.

- **TD-37 — Los clientes Supabase REST del backend ignoran `DATABASE_URL`.**
  `DealCleanerService` (scheduler), `SupabaseCategoryClient` (preview con IA) y la
  borrada de cuenta hablan con Supabase por REST/Admin API, no con la base configurada.
  En producción da igual, pero en local obliga a mantener el scheduler apagado (su
  limpieza borraría chollos de PRODUCCIÓN). Proponer: pasar la limpieza a SQLAlchemy.

## 🟠 Media — scheduler colgado (incidente 2026-12-10)

Arreglado en el PR #175 (desplegado el 2026-12-10): logs en `json-file` con rotación, logging por cola que no bloquea, `apscheduler` en `WARNING`, `command_timeout` de asyncpg y aviso de las programaciones con más de 15 min de retraso al chat privado `TELEGRAM_OPS_CHAT_ID`, nunca al canal Admin. A 2026-12-13 esa variable no está configurada en producción, así que el aviso queda solo en el log de la API ([pasos](08-deployment.md#-variables-clave-del-env-del-nas)). Queda:

- **TD-72 — Sin vigilancia del scheduler en sí.** El aviso solo salta si hay programaciones pendientes: si el scheduler se para un día sin programaciones, nadie se entera (revisión de precios, colas de redes, resúmenes). Opción: latido del scheduler (fichero o fila en la BD) y `healthcheck` del contenedor o aviso desde la API si no avanza.
- **TD-73 — Timeouts por lectura, no totales.** `requests` aplica el timeout a cada lectura: un servidor que manda datos muy despacio puede alargar una llamada (Amazon, descargas de imágenes) mucho más que el timeout nominal. Los clientes de supabase-py (portadas, blog) van con el timeout por defecto de su versión. Fijar plazos totales donde importe.

## 🟡 Baja — observabilidad y hardening de cuenta

- **TD-27 — `TelegramPanel` desborda 8 px a 375 px de ancho.** Preexistente (visto en la
  verificación visual de chollos de usuarios). Arreglar con `min-w-0`/`flex-wrap` en el
  panel y fijarlo con una comprobación a 375 px en el E2E.

- **TD-38 — Menores vistos en la prueba exhaustiva en local (2026-11-04).**
  (a) `AppearanceToggle` (menú lateral) provoca un *hydration mismatch* en consola
  (el tema se lee de `localStorage` solo en cliente). (c) Una subida de
  más de 5 MB que se salta la validación del cliente recibe la conexión cerrada en vez del
  413 (la web ya valida antes de subir).

- **TD-22 — Retirar los overrides npm temporales de `buenchollo-web`.**
  `overrides.miniflare.undici = 7.30.1` existe porque `@cloudflare/vite-plugin`
  1.65.0 arrastra `undici` 7.29.1 vía `miniflare` (GHSA-4qv8-2p9j-2685,
  GHSA-f72v-6w45-q472, GHSA-xjj6-f33q-929c): quitarlo cuando una versión
  estable del plugin traiga `undici >= 7.30.1`.
  `overrides["@tailwindcss/typography"]["postcss-selector-parser"] = 6.1.5`
  (GHSA-rj75-hqrm-r3gf): quitarlo cuando `@tailwindcss/typography` deje de
  fijar 6.0.10. Al retirar cada uno, `npm ls undici` /
  `npm ls postcss-selector-parser` y `npm audit` deben seguir limpios.
  Impacto bajo: son parches de la misma línea mayor, pero un override olvidado
  puede bloquear actualizaciones futuras.

- **TD-20 — Protección de contraseñas filtradas desactivada en Supabase Auth.**
  `auth_leaked_password_protection` (Advisor de Supabase, nivel WARN): Supabase
  Auth no comprueba las contraseñas nuevas contra HaveIBeenPwned.org. Los otros
  3 sub-items de este TD (funciones `SECURITY DEFINER` expuestas por RPC,
  `pg_trgm` en `public`, política de `user_roles` sin optimizar) ya están
  cerrados (ver el histórico de `PROJECT_STATUS.md`). Este último requiere
  un toggle manual en el dashboard (Authentication → Policies): no hay
  migración ni tool del conector MCP que lo aplique. Detalle completo (por si
  se automatiza en el futuro vía Management API): la configuración vive en el
  panel de Supabase Auth, no en el repositorio.
  Impacto bajo (no expone datos; endurece cuentas de usuario contra
  credential stuffing).

---

> 🔁 **Cómo usar esta página:** revisar al empezar cada tanda de trabajo. Al cerrar un
> item, borrar su entrada y anotar el cierre (fecha + commit) en `PROJECT_STATUS.md`.
