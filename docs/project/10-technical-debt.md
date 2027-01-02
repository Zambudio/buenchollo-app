# 🧾 10 · Deuda técnica

> **TL;DR** · Registro vivo de lo que falta o conviene mejorar **ahora mismo**.
> Solo items **abiertos**: cuando uno se cierra, se elimina de aquí (el histórico
> resuelto vive en [`PROJECT_STATUS.md`](../../PROJECT_STATUS.md)). Para consultar las decisiones de arquitectura, ver [`docs/adr/`](../adr/00-index.md).

Última revisión: **2026-12-24**.

---

## Decisiones pendientes del dueño

Lo que no se puede cerrar sin que el dueño elija. Si ya tiene TD, el detalle está allí.

- **Revisar en Admin antes de publicar.** Con `main,admin` en `INSTAGRAM_CHANNELS`, `FACEBOOK_CHANNELS` y `WHATSAPP_CHANNELS`, enviar un chollo a Admin para
  revisarlo ya lo publica en las redes. Quitar `admin` lo evita. El resumen del domingo ya no depende de eso: sale por `main`.
- **Retraso máximo de una programada manual.** No tiene tope: tras una caída larga sale igual, si el chollo no ha caducado.
- **Cuánto conservar** en las tablas que crecen sin límite (TD-117).
- **Otras ya apuntadas**: comportamiento del editor del blog (TD-107), antigüedad del precio «ANTES» (TD-101) y qué herramienta lee `.agents` (TD-112).

---

## 🔴 Alta — secretos de infraestructura

- **TD-114 — Regenerar claves: ya se puede.** Las versiones anteriores al 2026-12-24 podían escribirlas en los registros; la desplegada ese día ya no. Lo hace
  el dueño: la de catálogos de Awin (`AWIN_FEED_API_KEY`); el token de Tradedoubler
  (`TRADEDOUBLER_PRODUCTS_TOKEN`), si está puesto; y el del bot de Telegram, si `SENTRY_DSN` está puesto. Ponerlas en el `.env` del NAS y recrear
  `buenchollo-api` y `buenchollo-scheduler`, que además elimina los registros antiguos.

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
  datos al NAS. La publicación automática (PR #188) sumará hasta ~26 MB/día y está en marcha desde el 2026-12-23: tenerla en cuenta al mirar. Las portadas
  ilustradas del blog, en producción desde el 2027-01-02, pesan 203 KB de media, frente a 88 KB las anteriores: mirar también su efecto. Ver [ADR-028](../adr/ADR-028-presupuesto-transferencia-supabase.md).

## 🟠 Media — auditoría técnica 2026-11-18 (pendiente)

- **TD-54 — Transacciones confirmadas en varios sitios (AUD-11).** Hacen `commit()` `get_db`,
  algunos routers (`submissions`, `scheduled_tasks`, `telegram`) y repositorios (`affiliates`,
  `blog_autopublish`, `deal_autopilot` y `telegram/relay_repository`); el de `get_db` ocurre tras
  enviar la respuesta. Unificar la unidad de trabajo antes de responder y prohibir `commit()` en
  repositorios. Los jobs y workers, que abren su propia sesión, sí deben confirmar. Arreglo comprobado (2026-12-24) para confirmar antes de responder:
  `Depends(get_db, scope="function")` en toda la API a la vez, no ruta a ruta, y en una PR propia. Hoy solo lo usa el listado paginado de chollos.
- **TD-55 — `GET /deals/{slug}` devuelve borradores y programados (AUD-12)** y campos internos
  (`import_snapshot`, `price_reference_evidence`). La ficha pública ya los marca `noindex`,
  pero la API los sirve a quien adivine el slug. Requiere mover la vista previa de borradores
  del admin a un endpoint de admin antes de filtrar el público.
- **TD-57 — Frontend: bundle inicial de 790 kB y componentes grandes (AUD-17, AUD-18).**
  Medido el 2026-12-24: 789.782 bytes (235 kB comprimidos) antes del código de la página. Lo que
  más pesa: Supabase, unos 200 kB (~88 de *realtime*, además de Storage y PostgREST, que la web pública
  no usa); `react-dom`, 177 kB; `zod`, 85 kB; `sonner`, 33 kB. La ficha del chollo añade 327 kB (111
  comprimidos), casi todo `react-markdown`. El panel va aparte y no afecta a la web pública (editor,
  504 kB; analítica, 427; `admin.chollos`, 323). Arreglo: cargar al inicio solo el cliente de
  autenticación (`src/integrations/supabase/client.ts`), Storage al subir una imagen, y quitar `zod` de
  los parámetros de ruta. Es delicado porque toca el inicio de sesión (`src/routes/__root.tsx`).
  Además: extraer hooks y subcomponentes de
  `chollo.$slug.tsx`, `RecommendedAlertsBlock`, `TelegramPanel`, `admin.chollos.tsx` y
  `ScheduledDealsCalendar`; un único patrón de carga de datos (TanStack Query); `/blog` puede pedir el
  listado dos veces.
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

- **TD-62 — Menores de la auditoría.** Utilidades repetidas (formato de precio y de fecha, slug,
  paginación, `amazon.es/dp/…`); tres pilas HTTP (`requests`, `httpx`, `urllib`, relacionado
  con TD-25); `DealCreate`/`DealUpdate` con 28 campos duplicados; funciones de complejidad
  alta en afiliación y analítica; fugas de capas puntuales (router de Telegram con lógica de
  publicación; dos casos de uso de `submissions` que importan de `api`); dependencias de ida y vuelta entre módulos (p. ej. `alerts` y
  `notifications`, `categories` y `submissions`); clientes con estado creados por petición; `selectinload` en relaciones
  muchos-a-uno; `avatar_url` sin lista de hosts; `X-Request-Id` sin límite; IDs no UUID que
  dan 500; `ilike` sin escapar; `cloudflared` recibe
  todo el `.env`; logos de marca enlazados desde Wikimedia; tipos de la API escritos a mano. Detalle en el § 5.3 del informe de auditoría.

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
  Instagram fijan sus valores; lo correcto sería un `env_file` vacío en tests (2026-11-24). Los de integración
  ya no corren peligro: se saltan si `DATABASE_URL` no es local (`conftest.py`, 2026-12-24).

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

- **TD-99 — Límites conocidos de «Buscar en otras tiendas».** El precio es el del último catálogo de cada tienda y puede
  haber cambiado en su web:
  - Los lotes («7800X3D + placa») salen con su título, y también algún accesorio de marca poco conocida que no diga qué es.
  - La consola solo va delante si se busca ella o su marca, y si el título empieza por su nombre y cuesta 150 € o más (`wants_console`,
    `is_console`). «switch» a secas no cuenta: también es un conmutador de red. Si la tienda no la tiene, salen sus juegos y mandos.
  - Con «ps5», una consola agotada sale antes que un juego disponible: decidir si se deja así.
  - Con más de 2.000 artículos que no valen por delante, una búsqueda no llega al que sí vale: es el tope de lecturas. La pantalla lo dice.
  - El orden de las genéricas falla en casos sueltos: un cargador llamado «Portátil y Móvil Tipo C» sale como portátil, y las lavadoras de
    juguete o de camping, por baratas, van delante. Falta comprobar «xbox» con el catálogo real: ya adelanta las
    consolas de 150 € o más.
    «ordenador» en Carrefour empieza por accesorios titulados «Ordenadores…». «intel» puede empezar por algo «Inteligente», y «coolmod», por
    un lote, porque sus artículos no llevan la marca en el título.
    En Carrefour, «playstation» empieza por una estación de recarga y juegos, y «roomba», por una batería: también son nombres de marca.
  - Cada tienda aporta hasta 12 artículos y la lista común se corta en 20, así que una tienda puede quedar en `ok` sin ninguna fila. Subir
    `MAX_OFFERS` a 36 o avisarlo en `storeNotice` (lo decide el dueño).
  - Buscar un procesador también enseña equipos completos que lo llevan en el nombre. Descartarlos si la búsqueda empieza por un componente
    y el título por un equipo, tras probarlo con el catálogo real.
  - Si lo único que coincide tiene más de 72 h, la tienda responde `empty` y la web afirma que no lo tiene. Contar cuántas filas activas hay
    así en producción y, si las hay, responder `incomplete`.
  - Los catálogos se guardan 15 minutos en memoria por proceso: desactivar una tienda o sincronizarla puede tardar ese rato en notarse. La
    primera lectura es de 200 filas; bajarla ahorraría transferencia, pero añadiría lecturas. Medirlo antes.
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
  el canal. Ya pasaba con las demás claves. Es un cambio del compose de producción: hacerlo aparte, dando a cada uno solo sus variables. Con él,
  revisar el aislamiento de los contenedores: usuario de la pasarela de WhatsApp, puerto de la API en la red local y carpeta de las copias.
- **TD-100 — El número de mensaje de un envío resuelto más tarde no llega a `telegram_publications`**, solo a `telegram_relays`. Y si alguien copia a
  mano el mismo texto en el canal, puede apuntarse el suyo. Hoy nada lee ese número: hacerlo cuando haga falta.
- **TD-105 — Detalles del panel de Telegram** (revisión de la PR #230): los 1024 caracteres se cuentan en UTF-16, así que un texto al límite con muchos
  emojis puede bloquearse de más, y uno de 950 a 1024 puede pasarse si falla la tarjeta y hay que añadir el precio; publicar un `link.amazon` sin ficha
  guardada no reconoce el producto al evitar repeticiones. La manual más larga tiene 495 caracteres.
- **TD-106 — Descuento mínimo del 10 %: detalles que quedan** (PR #232). La decisión de publicar es correcta; lo que falla es el número que se enseña o la ficha.
  - Con un 9,5 % exacto la tarjeta puede enseñar «-9 %»: pinta el porcentaje que manda la web (`format.ts`) o el guardado, que puede ser el que informa
    Amazon. Arreglo: usar siempre `shown_discount` y redondear igual en la web.
  - Un automático cuyo descuento cae justo en ,5 al recalcularlo puede enseñar un punto más que antes.
  - Si se cancela el relanzamiento de un chollo ya publicado, su ficha sigue activa en la web, aunque no llegue al 10 %.
- **TD-120 — Una variante de otro precio puede dejar fuera un chollo que vuelve** (PR #238). La bajada se mide también contra la última variante publicada, y en
  tamaños o capacidades el precio normal es otro: si sale la de 65" a 880 € y luego la de 55" a 500 €, la de 65" no entra al bajar a 700 €. Entra cuando deja de
  estar en oferta y vuelve. De 663 fichas del dueño ya enviadas, 3 cumplen la condición previa; de las 19 bajadas de 7 semanas, ninguna se perdió. Encaja con «mejor
  perder una publicación que repetirla». Decide el dueño si se separan por tamaño (`_last_sent`, `deal_autopilot/application/returns.py`).
- **TD-121 — `sent_deals()` crece con el catálogo.** La revisión diaria lee la última publicación de todas las fichas: 864 filas y 150 KB el 2026-12-24, unos 8 MB al mes.
  Bastaría con pedir solo los productos que se van a proponer. No hace falta mientras siga por debajo del 1 % de los 5 GB
  ([ADR-028](../adr/ADR-028-presupuesto-transferencia-supabase.md)).
- **TD-97 — La imagen base del mensajero está fijada por huella** y no recibe parches sola. Revisarla al actualizar Telethon.

## 🟢 Baja — quitafondos del blog (2026-12-23)

- **TD-82 — Una foto que hiciera fallar siempre al quitafondos bloquearía la cola.** Todo fallo cuenta como caída general: la pasada se
  para y la siguiente vuelve a la misma carpeta, gastando IA cada vez. No se conoce ninguna foto que lo provoque. El aviso ya dice la
  carpeta y la foto; faltaría dejarla en borrador tras varios fallos seguidos con la prueba inicial correcta.
- **TD-83 — Hilo gris en las esquinas de la tarjeta clara, en tema claro.** El color se atenúa con la transparencia para que el recorte no
  deje un hilo blanco sobre la web oscura; en la tarjeta, sobre fondo claro, se ve una línea gris muy fina en las esquinas. En tema oscuro
  no se nota. Afecta a QNAP TS-233, Deco BE65 y Thunrlge. Arreglo: no atenuar el color en `_framed` ni en el lienzo cuando es una tarjeta.
- **TD-122 — El recorte rehecho puede dejar a escalones un marco fino.** Pasó con el ASUS XG27AQDMES el 2026-12-27 (causa en
  [`BLOG-AUTOPUBLICADOR.md`](../guides/BLOG-AUTOPUBLICADOR.md), «Problemas conocidos»). Posible arreglo: cuando lo que falta contrasta mucho con
  un fondo liso, tomar el contorno por color, que en esa foto sale entero. Medirlo antes con las fotos ya validadas.
- **TD-123 — Nombres del publicador del blog que aún pueden salir cortos o mal** (PR #254). Ninguno está en la cola medida el 2026-12-27:
  - «Sony Xperia 1 V» y «5 V»: la V se lee como voltios y el nombre se queda en «Sony Xperia». Por la forma no se distinguen de un cargador de 5 V.
  - «Smart Band 9 Pack»: «9 Pack» se lee como un lote de 9 y no se añade el 9.
  - «70mai»: la marca tiene solo tres letras seguidas, así que sus cifras cuentan como código y no se completa el modelo.
  - Si Amazon solo da una referencia interna, `short_name` corta el nombre largo en la cuarta palabra, aunque lo siguiente sea del modelo.
  - «de segunda generación», en letra, detrás del nombre: no se reconoce y la generación se repite.

## 🟠 Media — revisión general (2026-12-24)

- **TD-115 — Esperas con la conexión abierta y ediciones simultáneas.** (a) El envío desde el panel de Telegram, `_process_auto` y volver a la portada
  automática de una categoría retienen la conexión a la base de datos mientras esperan fuera. En los envíos, mover el `commit` afecta a la
  protección contra duplicados. (b) La revisión de precios puede pisar lo que alguien edite en el panel mientras consulta Amazon: releer
  con bloqueo antes de escribir. (c) Si el panel y la revisión diaria tocan la misma ficha a la vez puede haber un interbloqueo: pierde la revisión, que ese día queda como
  fallida, y el chollo publicado se conserva.
- **TD-116 — Transferencia de los listados** ([ADR-028](../adr/ADR-028-presupuesto-transferencia-supabase.md)). Los del blog leen el artículo entero para calcular el
  tiempo de lectura: guardarlo en una columna. Los de chollos traen columnas que no usan.
- **TD-117 — Tablas sin límite y lista de usuarios.** `notifications`, `admin_audit_log`, `telegram_relays` y el historial de tareas no se limpian nunca;
  falta que el dueño fije cuánto conservar. El panel enseña como mucho 200 usuarios y no lo avisa.
- **TD-118 — Colas de redes.** (a) Lo que salió en Telegram y se perdió para las redes por una caída solo se avisa: falta poder volver a encolarlo. (b) En
  Facebook, los errores de permisos (10, 200 y 210) gastan los 5 intentos, a diferencia de Instagram. (c) Instagram, al agotar los intentos, no
  pregunta si el contenedor llegó a publicarse. (d) Código parecido entre redes: `to_jpeg`/`fit_photo` y `channel_kind`. (e) Un 500 de Facebook con el error
  en JSON se reintenta y podría duplicar si llegó a publicarse. (f) Un fallo de TLS al conectar con Facebook se da por publicado, con aviso, aunque no
  salió: `requests` no distingue si falló al conectar o después. (g) La ventana de 24 h no es atómica en ninguna red: dos publicaciones simultáneas del
  mismo chollo dejan dos en la cola. (h) Un chollo sin guardar en la web solo se repite en redes con el botón «Publicar otra vez».

- **TD-119 — Una automática a 15 min justos de una manual se prepara y luego se retira.** Al prepararla se compara la hora teórica (9:45 con una manual a
  las 10:00) y al publicar, la real (9:45:03), que ya queda a menos de `AUTOPILOT_MANUAL_GAP_MINUTES`. Vuelve a la cola y no sale nada mal, pero se pierde
  ese hueco y se gasta una llamada a Amazon y a la IA: usar `scheduled_at` en `AutopilotPolicy.conflict`.

- **TD-107 — Publicador y editor del blog.** (a) Un artículo programado al que se le vacía algo obligatorio se publica igual, y el
  autoguardado escribe directamente en el artículo ya publicado: el dueño decide cómo debe comportarse el editor. (b) Un fallo al bajar una foto o al
  subirla a Storage para toda la pasada y se reintenta cada hora, repitiendo portada y subidas. (c) Si las tres carpetas más
  antiguas fallan por algo que no es de ningún servicio, ocupan los tres intentos de cada pasada.
- **TD-109 — Entrada y bienvenida en la web.** (a) Un admin que entra por `/login?redirect=/admin` acaba en la portada, porque `/admin` se
  monta antes de que responda `/auth/me`: `admin.tsx` debe esperarla. (b) `registro.tsx` repite la petición de bienvenida que ya hace
  `AuthProvider`, y la marca de «enviada» de la API no es atómica: dos peticiones a la vez pueden enviar dos correos.
- **TD-110 — Pruebas y CI.** (a) Marcar como obligatorio el check del mensajero en `main` y `develop` (ajuste del dueño en GitHub); el de la
  pasarela de WhatsApp ya lo es. Antes hay que quitar el filtro `paths` de `telegram-mensajero.yml`: solo se ejecuta si cambia esa carpeta, y un check
  obligatorio que no se ejecuta deja bloqueadas las demás PR. (b) La mitad del tiempo de las unitarias es codificar WebP en las pruebas del publicador del blog: usar fotos pequeñas o dobles.
  (c) Faltan pruebas del latido, de los límites diarios de `store_search`, del montaje de `deal_autopilot/factory.py` y de `server.js`, y un
  humo de rembg. (d) `TelegramPanel.test.tsx` espera 700 ms reales, y
  `useAuth.test.tsx` da 50 ms fijos a cada paso y puede fallar con el PC cargado: usar `waitFor`. (e) Acciones de GitHub y Node 20 sin soporte; `pytest-asyncio` y `pip-audit`
  sin fijar. (f) `uptime.yml` pide cada 15 min y GitHub lo ejecuta cada 3-10 h. (g) `test_scheduled_tasks_api.py` necesita un perfil que crea
  `test_blog_api.py`: que cree el suyo. (h) La CI no pone `SCHEDULER_ENABLED=false`, y el 2026-12-24 una de integración falló en `main` a
  las :50:00: la publicación programada real cogió su fila y pidió el precio a Amazon sin credenciales. Falta confirmar qué prueba deja encendido el planificador y apagarlo.
- **TD-111 — Subir Baileys a 7.0.2 o posterior.** En `develop` y probado contra WhatsApp; al hacerlo, quitar el acuse propio
  (`whatsapp-gateway/src/status.js`) y ver si sobra el envío propio de imágenes. Guía: [`WHATSAPP.md`](../guides/WHATSAPP.md#cortes-cada-50-minutos).
- **TD-112 — Archivos por quitar o mover.** `buenchollo-api/data/categories.json` lo escribe la aplicación en marcha y está versionado: pasarlo a la
  base de datos. `.claude/skills` y `.agents/skills` son idénticas (8,7 MB cada una): dejar una cuando el dueño confirme qué herramienta lee
  `.agents`. `scripts/manuals_to_main.py` y su prueba: borrar después del 2026-12-25 a las 14:00, cuando hayan salido las manuales pasadas al
  canal principal. `scripts/backfill_canonical_urls.py`: borrar cuando se confirme que se ejecutó en producción (con TD-32). `public/email/` (5
  imágenes) no se usa en el repositorio, pero puede estar enlazada desde correos enviados o plantillas de Supabase: comprobarlo y borrar.
  `home-hero-neon.jpg` (544 KB): pasar a WebP.
- **TD-113 — Revisiones de seguridad periódicas.** gitleaks solo mira los commits de cada push o PR: añadir una pasada semanal de todo el
  historial. Repasar la configuración de producción con el informe de la revisión general, que tiene el dueño.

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
- **TD-48 — Los chollos de redes no se pueden programar desde el panel.** El panel oculta la
  programación en esos chollos, y el formulario con estado «programado» y el calendario piden un
  ASIN válido. La API sí acepta una programación sin ASIN, pero el worker solo la envía a Telegram: la parte
  web exige ASIN y falla sin él. Hoy se publican a mano tras revisar.
- **TD-49 — Catálogo local de feeds sin purga por desuso.** Una sincronización sustituye la
  generación anterior, pero un feed deseleccionado o un programa deshabilitado conservan sus
  filas. Pesa más desde Carrefour: unos 117 MB de los 500 del plan gratuito. Borrarlas al
  sincronizar y quitar a la vez `generation` y `last_synced_remote`; si no, al volver a marcar el
  feed saldría «sin cambios» con el catálogo vacío.
- **TD-108 — Afiliación y «Buscar en otras tiendas»: tres arreglos y una limpieza.** (a) Importar una
  oferta o comprobar la adhesión retiene una conexión de la base de datos mientras responde la red
  (3 intentos de 15 s; hay 5 conexiones por proceso): cerrar la transacción antes. (b) La
  comprobación previa a publicar solo mira el dominio del enlace: comparar también el identificador
  de afiliado de Awin con `AWIN_PUBLISHER_ID`. (c) `store_search` usa reglas internas de
  `deal_autopilot`, `deals`, `blog_autopublish` y `products`: mover lo común a un sitio neutral cuando
  la publicación automática esté asentada.
  (d) «65w coche», «65w pared» y «15w inalambrico» no encuentran cargadores: añadir esas palabras a `_CHARGING_WORDS`
  (`store_search/domain/matching.py`).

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
  el precio (también en su tarjeta, ADR-036), pero las tarjetas de los activos siguen mostrando el último precio conocido.
  Con la revisión diaria solo ocurre si Amazon falla de forma prolongada. Opción: ocultar o
  marcar el precio en tarjetas cuando `last_price_check_at` supere 24 h.
- **TD-42 — Las alertas de usuario no vuelven a avisar de un chollo reactivado.**
  `AlertMatcher` deduplica por (alerta, deal) para siempre: quien ya recibió ese chollo no
  recibe su vuelta. Decidido así por prudencia; revisar con las alertas de precio de Fase 3.
- **TD-43 — Volver a dar de alta desde el panel un producto sin ASIN crea otro chollo.**
  El panel solo reconoce el producto por `external_id`; las propuestas sí buscan también
  por URL canónica y reactivan el existente. Unificar la búsqueda en `DealService`.
- **TD-44 — Menores de la revisión final del catálogo permanente.** (1) Un producto que
  entra y sale de stock a diario se reactiva cada día y sube a «Últimos» (para
  volver a publicarlo sí hacen falta 10 días). (2) Sin credenciales de Amazon todos los lotes fallan
  y aun así el run queda `completed`: registrar cuántos lotes fallaron o marcarlo fallido.
  (3) Revivir un chollo caducado como `scheduled` oculta su ficha indexada hasta la hora
  programada. (4) Sin savepoint por listing: un error de BD en uno revierte la revisión
  entera. (5) `started_at` y `finished_at` del run son el mismo instante (previo).
- **TD-45 — Menores del registro de publicaciones de Telegram.** (1) La corrección de
  precio solo cambia la primera línea 💶 y la primera «⚠️ Finaliza el» (un texto editado con
  dos líneas de precio o «⚠» sin selector de variante queda a medias) y no añade la fecha de
  fin si la publicación original no la tenía. (2) El panel registra los precios del chollo
  guardado, no los del texto editado si el formulario estaba sin guardar. (3) El panel no
  descarta respuestas tardías al cargar la última publicación. (4) Cerrado el 2026-12-24. (5) Reenviar a mano
  desde el canal Admin al oficial no queda registrado.
- **TD-124 — Revisar la comprobación diaria al llegar a unos 4.000 productos.** Se comprueban todos cada noche, también los automáticos: hasta el 2026-12-31 estos
  dejaban de comprobarse a los 30 días de publicarse, y desde el 22 de enero de 2027 sus fichas sin oferta se habrían quedado sin precio. Con 1.042 productos son
  105 peticiones y unos 95 MB de Supabase al mes. Al ritmo actual serían unos 7.400 en un año: 745 peticiones y unos 680 MB. Aprieta antes Supabase (5 GB para todo,
  [ADR-028](../adr/ADR-028-presupuesto-transferencia-supabase.md)) que Amazon, que empieza en 8.640 peticiones al día, aunque después
  [depende de las ventas](https://affiliate-program.amazon.com/creatorsapi/docs/en-us/concepts/api-rates). La revisión no pasa de 4.000 por noche
  (`MAX_BATCHES_PER_RUN`), empieza por los que llevan más sin comprobar y lo avisa en el registro. **Al llegar**: leer solo las columnas que usa y, si no basta,
  comprobar lo que no está en oferta cada 2 o 3 días. Mirarlo antes si el registro dice «Amazon limita las peticiones» varias noches seguidas.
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
  antiguas, para que un proyecto Supabase nuevo salga igual que producción. `ix_deals_title_trgm` y los `idx_*` de Supabase tampoco están en los
  modelos: `alembic revision --autogenerate` puede proponer borrarlos, así que hay que revisarlo a mano.

- **TD-37 — Los clientes Supabase REST del backend ignoran `DATABASE_URL`.**
  `DealCleanerService` (scheduler), `SupabaseCategoryClient` (preview con IA) y la
  borrada de cuenta hablan con Supabase por REST/Admin API, no con la base configurada.
  En producción da igual, pero en local obliga a mantener el scheduler apagado: marcaría como
  caducados chollos de PRODUCCIÓN (`mark_expired_deals`; ya no
  borra ninguno). Proponer: pasar los dos a SQLAlchemy.

## 🟠 Media — scheduler colgado (incidente 2026-12-10)

Arreglado en el PR #175 (desplegado el 2026-12-10): logs en `json-file` con rotación, logging por cola que no bloquea, `apscheduler` en `WARNING`, `command_timeout` de asyncpg y aviso de las programaciones con más de 15 min de retraso al chat privado `TELEGRAM_OPS_CHAT_ID`, nunca al canal Admin. A 2026-12-13 esa variable no está configurada en producción, así que el aviso queda solo en el log de la API ([pasos](08-deployment.md#-variables-clave-del-env-del-nas)). Queda:

- **TD-72 — Sin vigilancia del scheduler en sí.** El aviso solo salta si hay programaciones pendientes: si el scheduler se para un día sin programaciones, nadie se entera (revisión de precios, colas de redes, resúmenes). Opción: latido del scheduler (fichero o fila en la BD) y `healthcheck` del contenedor o aviso desde la API si no avanza. Además, los trabajos viven en memoria: lo que toque con el contenedor parado se pierde (el correo de las 21:00, los catálogos de Awin; el resumen del domingo, solo si está parado de 22:32 a medianoche, y el lunes a las 09:03 se avisa). Guardar la última ejecución de cada uno permitiría recuperarlo y serviría de latido.
- **TD-73 — Timeouts por lectura, no totales.** `requests` aplica el timeout a cada lectura: un servidor que manda datos muy despacio puede alargar una llamada (Amazon, descargas de imágenes) mucho más que el timeout nominal. Los clientes de supabase-py (portadas, blog) van con el timeout por defecto de su versión. Fijar plazos totales donde importe.

## 🟡 Baja — observabilidad y hardening de cuenta

- **TD-27 — `TelegramPanel` desborda 8 px a 375 px de ancho.** Preexistente (visto en la
  verificación visual de chollos de usuarios). Arreglar con `min-w-0`/`flex-wrap` en el
  panel y fijarlo con una comprobación a 375 px en el E2E.

- **TD-38 — Menores vistos en la prueba exhaustiva en local (2026-11-04).**
  Queda (c): una subida de
  más de 5 MB que se salta la validación del cliente recibe la conexión cerrada en vez del
  413 (la web ya valida antes de subir).

- **TD-22 — Retirar los overrides npm temporales de `buenchollo-web`.** `npm audit` completo no sale
  limpio: quedan `jsdom`/`parse5` (salto de versión mayor), `minimatch` por typescript-eslint y
  `postcss-selector-parser`, todo de desarrollo. `npm run audit:prod` sale limpio.
  `overrides.miniflare.undici = 7.30.1` existe porque `@cloudflare/vite-plugin`
  1.65.0 arrastra `undici` 7.29.1 vía `miniflare` (GHSA-4qv8-2p9j-2685,
  GHSA-f72v-6w45-q472, GHSA-xjj6-f33q-929c): quitarlo cuando una versión
  estable del plugin traiga `undici >= 7.30.1`.
  `overrides["@tailwindcss/typography"]["postcss-selector-parser"] = 6.1.5`
  (GHSA-rj75-hqrm-r3gf): quitarlo cuando `@tailwindcss/typography` deje de
  fijar 6.0.10.
  `overrides.ws = 8.23.1`: `@cloudflare/vite-plugin` 1.65.0 pide 8.22.0 y `miniflare`, 8.21.0; quitarlo
  cuando ambos pidan 8.23.1 o posterior. Al retirar cada uno, `npm ls undici` /
  `npm ls postcss-selector-parser` / `npm ls ws` y `npm run audit:prod` deben seguir limpios.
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
