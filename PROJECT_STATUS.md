# PROJECT_STATUS — BuenCholloTech

*Última actualización de producción: 2027-01-02 (#268, release #269).*

> Bitácora cronológica inversa. Estado operativo vigente: [`docs/project/11-current-state.md`](docs/project/11-current-state.md); pendientes abiertos: [`docs/project/10-technical-debt.md`](docs/project/10-technical-debt.md).

## 2027-01-02 · Banner de la portada con el azul de la marca (pendiente de despliegue)

- **Cambio** (decisión del dueño): la ciudad de neón deja paso a un portátil, unos auriculares y un móvil, con la misma estética que las portadas del blog. Textos, botón y enlace, iguales.
- **Cómo**: el fondo es CSS (`.home-hero`) con los azules de la paleta, igual en claro y oscuro; el dibujo va aparte, a la derecha del texto o, en móvil, encima. Nunca detrás.
- **Peso**: de 544 KB a 23, 35 o 54 KB según la pantalla (WebP en tres tamaños). `home-hero-neon.jpg`, borrada: nada más la usaba.

## 2027-01-02 · Portadas del blog con el azul de la marca (pendiente de revisión y despliegue)

- **Por qué**: las ilustradas de la mañana estaban recargadas y cada una iba por su lado. El dueño quiere una estética única, con el azul del canal.
- **Ahora**: un solo producto en dibujo de cómic, blanco y grafito con detalles en cian, sobre el mismo azul, con la misma luz, sombra y tamaño. La IA entrega el producto sin fondo y el
  fondo lo pone `cover_canvas.py`, así que el azul no depende de ella. Sin personas ni ciudad.
- **Lo guardado con otro estilo no se reutiliza**: `CoverJob` apunta una versión que sale de los textos y de la paleta; los intentos gastados siguen contando.
- **Peso**: 32 KB de media en 9 muestras, antes 216 (TD-74).
- **`covers --again`**: también rehace las que ya tienen portada ilustrada. Pasos en [`BLOG-AUTOPUBLICADOR.md`](docs/guides/BLOG-AUTOPUBLICADOR.md#rehacerlas-todas-con-el-estilo-azul-pendiente).

## 2027-01-02 · Portadas del blog ilustradas (#268, desplegada a las 12:54)

- **Cambio** (decisión del dueño): las portadas pasan de foto oscura con luz azul a ilustración de cómic urbano con neón, como la cabecera de la web.
- **Artículos nuevos**: el publicador genera siempre tres variantes, aunque la carpeta traiga imágenes, y publica la mejor. Si no sale ninguna, borrador con aviso.
- **Publicados**: comando `covers` (generar, revisar, aplicar y deshacer), del más reciente al más antiguo, reanudable y sin tocar texto, slug ni fechas.
  Cambiadas las 43: los 42 publicados y el programado (`mejores-nas-domesticos-2027`, que hizo de prueba). Elegidas a ojo: en 8 se cambió la variante y 4 se
  repitieron (monitores gaming, enchufes, cámaras de coche y estaciones meteorológicas). 141 imágenes, unos 2,4 USD (estimado).
- **Comprobado en producción**: solo cambiaron la portada, su alt y la imagen para compartir; texto, slug y fechas, iguales. Listado, carrusel y fichas
  en escritorio y móvil, y `og:image` de las 42. Peso medio: 203 KB, antes 88 (TD-74).
- **De paso**: 14 artículos antiguos tenían como imagen para compartir un nombre de archivo, no una dirección; al aplicar usan la portada.
- **De la revisión de la #268**: lo pagado se guarda en `backups/` y se reanuda, con tope de seis imágenes por artículo entre pasadas; un programado del publicador con la
  portada antigua se retiene con aviso; un solo proceso por carpeta; el panel envía solo lo editado y avisa si la portada cambió; respuestas de la IA y descargas, comprobadas.
- **Instalación**: release #269, `c248b4c`; sin migración, dependencias ni variables nuevas; `docker restart` de la API y el scheduler.
- **Volver atrás**: las portadas, con `covers --undo` en las cuatro carpetas de copias; el código, con el share en `241dd4f` y reinicio de los dos. Guía:
  [`BLOG-AUTOPUBLICADOR.md`](docs/guides/BLOG-AUTOPUBLICADOR.md#cambiar-las-portadas-publicadas-covers).

## 2026-12-31 · Lo que no está en oferta, como catálogo (#263 y #264, desplegadas el 1-ene a las 00:28)

- **Problema**: 823 fichas sin oferta frente a 206 activas, con sellos rojos y solo visibles buscando por texto. Y 485 terminadas por fecha que nunca volvían,
  aunque 71 cumplían ya las reglas: la revisión tomaba la fecha de Amazon por una puesta a mano.
- **Ahora** ([ADR-036](docs/adr/ADR-036-sin-oferta-como-catalogo.md)): aspecto normal, «Actualmente no está en oferta» y último precio con su fecha; en la búsqueda, `/explorar` y las
  categorías, detrás de lo vigente. Lo terminado por fecha vuelve: los atrasados solo a la web y, en adelante, 5 al día como mucho en la cola.
- **Con ella** (#264): la revisión diaria comprueba todos los productos, sin el límite de 30 días de los automáticos, y espera si Amazon limita las peticiones (TD-124).
  También `ws` 8.23.4, por dos avisos de gravedad alta.
- **Migración** `20261231180000`: dos columnas en `deals`. Variable opcional `AUTOPILOT_DATED_RETURNS_PER_DAY`. Copia previa: `bct-prod-20261231T231905Z.dump`.
- **Instalación**: release #265, `c9b3df2`. Scheduler parado a las 00:26, API reiniciada con la migración (unos 35 s) y scheduler en marcha a las 00:28. El resto no se tocó.
- **Volver atrás**: parar el scheduler; `alembic downgrade 20261224210000` con el código nuevo; volver el share a `fbf9c6e`; reiniciar la API y arrancar el
  scheduler. Detalle en la [guía](docs/guides/PUBLICACION-AUTOMATICA.md#los-que-terminaron-por-fecha). La web, revirtiendo la release.
- **Comprobado**: salud 200, web en móvil y escritorio, categorías con sus páginas y registros sin errores. 596 atrasados marcados.
- **Por ver**: la primera revisión de precios, el 1-ene sobre las 02:28 (la tarea cuenta cada hora desde que arranca el scheduler), y que los atrasados que vuelvan no
  entren en la cola ni generen alertas (consultas en la guía).

## 2026-12-30 · «Los chollos de la semana», siempre con 10 y en el canal principal (#258, desplegada el 31-dic a las 00:21)

- **Problema**: el del 27-dic salió con 7 chollos y solo en Admin. Había de sobra (159 publicados esa semana), pero las URL a la vista no cabían en los 1024
  caracteres del pie de foto y se quitaban chollos. A WhatsApp fueron los mismos 7. El envío a Admin era el diseño original.
- **Ahora** ([detalle](docs/project/11-current-state.md)): enlaces detrás de «Ver en Amazon», precio consultado en Amazon al salir y publicación por el mensajero,
  una sola vez por semana, con reintento tras un reinicio y aviso si no sale ([ADR-031](docs/adr/ADR-031-mensajero-telegram.md)).
- **Hora**: 22:32 en vez de 22:30, para no coincidir con las programadas y automáticas (pasos cada 5 min). El 27-dic una automática salió a la vez.
- **De la revisión**: a mano solo se publica en domingo, y sus rechazos no gastan los intentos de la noche. Un producto sin datos en Amazon se descarta
  sin parar el resumen. Lo que es seguro que no salió se reintenta. El año del pie de la web ya no da error de hidratación en Nochevieja.
- **Limitación conocida**: si el proceso cae después de encolar WhatsApp y antes de registrarlo, y luego consta que Telegram no salió, el reintento lo pide
  otra vez. La cola descarta el texto idéntico durante 24 h: solo se duplicaría si además cambia un precio o un chollo.
- **Con ella** (#260): `ws` 8.23.2 y `js-yaml` 4.3.3, por avisos de gravedad alta publicados el 30-dic.
- **Instalación**: release #259, `e87dbec`. Sin migración ni variables nuevas.
- **Volver atrás**: el share a `64c469d` y `docker restart buenchollo-api buenchollo-scheduler`.
- **Por ver**: la primera salida real, el domingo 3-ene a las 22:32, y que WhatsApp acepte el texto con la imagen (unos 1.900 caracteres; hasta ahora, 1.351).

## 2026-12-27 · El blog nombra el producto que enlaza (#254, desplegada a las 10:54)

- **Problema**: el artículo de monitores llamaba «HP OMEN 27q» (165 Hz) al «OMEN 27q G3» (240 Hz) que enlazaba, y dejaba opiniones entre paréntesis dentro del nombre.
  El artículo del 27 se corrigió a mano: contenido y una foto (copia en `buenchollo-api/backups/monitores-20261227/`, solo en el NAS).
- **Ahora** ([guía](docs/guides/BLOG-AUTOPUBLICADOR.md)): las consultas de fichas a Amazon traen también el modelo, y con él se completa el nombre en todas las menciones.
  Un sustituto con el código de otro modelo se descarta, el paréntesis que opina pasa a ser el motivo y se respetan las siglas.
- **Fuera**: los casos de la TD-123, entre ellos los Xperia 1 V y 5 V.
- **Instalación**: release #255, `ce40aad`; API y scheduler reiniciados. Sin migración, variables ni dependencias nuevas.
- **Volver atrás**: el share a `9fea85f` y `docker restart buenchollo-api buenchollo-scheduler`.
- **Comprobado**: salud 200 y registros sin errores. Fichas con el modelo; en 8 chollos activos, el precio de Amazon coincide con el publicado. El artículo de las 21:00 no ha cambiado.
- **Por ver**: el primer artículo que monte el publicador con esta versión.
- **Incidencia ese día (9:09-10:39)**: unas consultas de diagnóstico dejaron conexiones del pooler en solo lectura y varios trabajos fallaron a ratos. Se restablecieron
  y no se perdió ninguna publicación. Cómo evitarlo: [`NAS-SSH.md`](docs/guides/NAS-SSH.md#6-precauciones-y-trampas-conocidas).

## 2026-12-24 · Tres avisos de alertas al día y el resto, agrupado (#250, desplegada a las 19:08)

- **Problema**: desde la #245 una alerta amplia genera un aviso por publicación.
- **Ahora** ([ADR-035](docs/adr/ADR-035-avisos-de-alertas-agrupados.md)): 3 avisos sueltos por persona y día, y uno agrupado que se actualiza sin volver a constar como
  no leído y lleva a sus chollos. Un chollo sigue contando una vez por persona, también dentro del agrupado.
- **De paso**: un fallo al avisar ya no deshace lo publicado a mano.
- **Migración** `20261224210000`: una columna nula y su índice en `notifications`. Copia previa: `bct-prod-20261224T175628Z.dump`.
- **Instalación**: release #251, `e6f4885`; web, API y scheduler. WhatsApp y el mensajero no se tocaron.
- **Volver atrás**: parar el scheduler; `alembic downgrade 20261224120000` con el código nuevo (con la API en marcha, o parada y con `docker-compose run`, como en
  [la guía](docs/guides/PUBLICACION-AUTOMATICA.md#volver-atrás)); volver el share a `22d9b72`; reiniciar la API y arrancar el scheduler. La web, revirtiendo la release #251.
- **Comprobado hasta las 19:40**: salud 200 y ningún error en los registros. Las automáticas de las 19:15 y las 19:30 salieron en la web y en las redes con cupo. Quien ya
  pasaba de 3 recibió un único agrupado, que pasó de 1 a 2 chollos sin avisar otra vez, y su página los enseña. Los 820 avisos anteriores, idénticos.
- **Por ver**: el primer cambio de día.

## 2026-12-24 · Lo programado, con el precio real y avisando en la web (#245, desplegada a las 14:47)

Tres decisiones del dueño ([ADR-034](docs/adr/ADR-034-programados-con-precio-real.md)). Sin migración ni variables nuevas.

- **Precio**: a su hora, una programación de Amazon sale con el precio, el descuento, el ahorro, la tarjeta y los textos de ese momento, también con la web
  pendiente. Si ya no cumple las reglas no sale, y si Amazon no responde se reintenta 30 minutos y queda en error. Cierra la TD-104.
- **Textos del dueño**: las cifras claras se ponen al día y las frases que podrían ser falsas se quitan, con una nota en el panel.
- **Otras tiendas**: siguen saliendo con el precio escrito, porque no hay dónde consultarlo. Es la única excepción.
- **Alertas**: lo programado y lo automático avisan en la web al publicarse. Un aviso por persona y chollo, también en lo publicado a mano; dos procesos
  a la vez no lo repiten. Cierra el punto (c) de la TD-115.
- **WhatsApp**: descarta lo que lleva más de 24 h en la cola, sin aviso a Admin, y «Publicar otra vez» también repite allí.
- **Antes de instalar**, simulación de solo lectura con las 10 programadas pendientes: 9 con el mismo precio y sus textos intactos, y una que no saldrá
  porque Amazon no tiene stock.
- **Instalación**: release #247, `aa76860`; web, API y scheduler. WhatsApp y el mensajero no se tocaron. Volver atrás: el share en `9adb67f` y recrear los dos
  contenedores; la base de datos no se toca.
- **Comprobado hasta las 16:05**: salud 200 y ningún error en los registros. Tres automáticas (15:00, 15:15 y 15:30) y la manual de las 16:00, una sola vez cada
  una en Telegram y la web, con el mismo precio que Amazon. Ocho avisos de alerta, uno por persona y chollo, todos de esas cuatro y ninguno de las anteriores.
- **Por ver**: el primer cambio de precio en una programada y el primer descarte de WhatsApp.

## 2026-12-24 · Los chollos que vuelven, a la cola automática (#238, desplegada a las 12:08)

- **Problema**: la revisión de madrugada mandaba a Admin los chollos que volvían a estar en oferta, y el dueño los reenviaba a mano.
- **Ahora** entran en la cola automática, igual que los programados que no salieron por precio, stock o descuento. Se comprueban otra vez en Amazon y salen en el
  canal principal, la web y las redes. Se actualiza la ficha que ya tenían ([ADR-033](docs/adr/ADR-033-reofertas-a-la-cola-automatica.md)).
- **Reglas**: mínimo del 10 % y sin precio mínimo para estos; el resto conserva el 20 % o 15 % y los 12 €. 10 días sin repetir, contados desde que salió.
- **Tras la revisión independiente** (mismo día): lo que publica el dueño cierra el de la cola; un descarte pasajero vuelve al vencer su plazo; entran también los
  «Programar de nuevo» que no salieron y los que volvieron antes de los 10 días; lo caducado con el automático parado no reaparece.
- **Tras la segunda revisión**: solo vuelve lo que ha bajado desde la última publicación, suya o de una variante; lo que quita el dueño no vuelve en 7 días
  aunque viniera de una cancelada; se deja de insistir a los 14 días; los textos de la ficha solo se cambian si citan la oferta.
- **Panel**: la cola dice de dónde viene cada uno y cuándo se publicó por última vez.
- **Migración** `20261224120000`: cinco columnas en `autopilot_candidates`. Para volver atrás hay que deshacerla antes
  ([guía](docs/guides/PUBLICACION-AUTOMATICA.md#volver-atrás)).
- **Instalación**: release #244, `9adb67f`; web, API y scheduler. Copia previa: `bct-prod-20261224T105737Z.dump`. WhatsApp y el mensajero no se tocaron.
- **Comprobado hasta las 14:07**: salud 200 y ningún error en los registros. Seis automáticas (12:15 a 13:30) y la manual de las 14:00, una sola vez cada una en
  Telegram y la web. La manual salió en las tres redes; las automáticas, en las que tenían cupo en ese momento (la de las 13:15, en ninguna). La de las 13:45 se retiró por estar cerca de la manual.
- **Por ver**: los primeros que vuelven entran con la revisión de las 2:00 del 2026-12-25.

## 2026-12-24 · Revisión general (#236, desplegada a las 9:31)

Repaso de todo el proyecto, sobre `204fdfb`. Lo que queda por hacer está en TD-107 a TD-119 y, lo que decide el dueño, en
[«Decisiones pendientes del dueño»](docs/project/10-technical-debt.md#decisiones-pendientes-del-dueño).

### Seguridad

- **Registro y Sentry sin secretos**: `app/core/redaction.py` los quita por valor (los de `Settings`) y por forma. Sentry ya no recibe las variables
  locales, los errores de SQL no llevan los valores, un fallo al arrancar no imprime los del `.env` y los correos salen enmascarados (cierra ese punto de la TD-62).
- **Límite de 1 MB por petición** en toda la API (5,5 MB en la subida de imágenes). Los 422 ya no repiten lo recibido.
- **Filtro SSRF**: bloquea también las IPv6 que llevan dentro una IPv4.
- Fuera cuatro variables de Amazon que nadie leía; un `.env` que las tenga arranca igual.

### Backend y scheduler

- **Catálogo**: el plazo de borrado de 30 días empieza de nuevo cuando el chollo vuelve a ofrecerse. Antes, una ficha recién republicada que se
  agotaba otra vez se podía borrar con sus votos y comentarios ([ADR-017](docs/adr/ADR-017-catalogo-permanente.md)). También al publicar a mano un borrador, y
  nunca se borra un chollo activo o programado, aunque lo republiquen mientras corre la revisión diaria.
- **Trabajos**: se montan en `app/scheduler.py` y tienen 5 min de margen si empiezan tarde; antes se descartaban con más de 1 segundo de retraso.
- **Menos transferencia**: cada visita a un artículo lee solo su id y su contador. Consultar la analítica ya no borra datos; de eso se encarga el trabajo de las 3:30.
- **Conexiones**: la vista previa y el enriquecido de productos, y el refresco de portadas, sueltan la base de datos antes de esperar a Amazon o a la IA.
- Un doble clic en favoritos no da error, las alertas se avisan en bloque y los modelos declaran índices que ya existían en la base.

### Publicación en redes

- **Sin repetir**: Instagram y Facebook no encolan el mismo chollo dos veces en 24 h, como ya hacía WhatsApp. Si el dueño lo repite a propósito, sí sale otra
  vez en las dos ([cuándo cuenta como repetirlo](docs/guides/INSTAGRAM.md#repetir-un-chollo)). Lo de un chollo caducado se descarta y se avisa.
- **Facebook**: si la conexión se corta al publicar, se da por publicado y se avisa. **Instagram**: un token no válido para la cola sin gastar intentos.
- **WhatsApp**: mientras la pasarela se reconecta se espera un paso; solo avisa si sigue igual en el siguiente.
- **Programadas**: una manual cuyo chollo ha caducado no se publica. En el panel sale como «Cancelado por stock», con el motivo «El chollo caducó antes
  de publicarse». Si una salió en Telegram pero no se pudo guardar, el aviso dice que puede faltar en las demás redes.
- **Parada del scheduler**: Docker le da hasta 2 min para acabar lo que esté enviando.
- **Contrato**: `POST /v1/telegram/notify` exige `text` (422 si falta) e ignora `short_description` y `public_url`. Cierra la TD-45 (4).

### Pasarela de WhatsApp

- Arreglado el corte cada 50 minutos: la pasarela acusa las historias de contactos, que Baileys 7.0.0-rc14 dejaba sin respuesta (335 de los 366 cortes en
  13 días). El registro ya no recoge datos de la sesión. Llevó reconstruir la imagen ([`WHATSAPP.md`](docs/guides/WHATSAPP.md#cortes-cada-50-minutos)).

### Publicador del blog

- Una caída de Amazon, Drive o Storage para la pasada sin gastar la cola ni crear borradores, como ya pasaba con la IA. Una carpeta que falla no bloquea a las
  demás, una duplicada avisa y una portada que no se abre se descarta.
- La reserva de una carpeta se renueva mientras se importa y se recupera si el scheduler se reinicia.

### Buscar en otras tiendas

- La consola solo va delante si se busca ella o su marca («god of war ps5» busca el juego). Mejor reconocidos los cargadores, las baterías y los reacondicionados.
- Los resultados de los catálogos se guardan 15 min en memoria, para gastar menos transferencia. Sincronizar un feed de Awin ya no pisa lo que se marque entretanto.

### Web

- **Sesión**: un corte de red no quita los permisos, los datos se cargan una sola vez y la caché se vacía al cambiar de cuenta.
- **Perfil y alertas**: no se pierde lo que se está escribiendo ni se guarda un perfil sin cargar; las alertas recomendadas comparten la lista.
- **Navegación**: `/explorar` y `/blog` toleran cualquier parámetro, los filtros no buscan a cada tecla y una ficha no arrastra la foto ni los comentarios de la anterior.
- **Panel automático**: un fallo del refresco no lo borra. El cliente de Supabase ya no se crea en el servidor.
- **Limpieza**: 35 archivos y 26 dependencias sin uso menos; actualizados `cross-spawn` y `semver`.
- **Falta probar con una cuenta real**: Google, correo y contraseña, confirmación, recuperación y cambio de cuenta.

### Pruebas, CI y limpieza

- La CI corre también en las PR a `develop`. Las pruebas de integración se saltan si la base de datos no es local, y otra prueba exige una sola cabeza de Alembic.
- Borrados los scripts de un solo uso (`dev_local.sh`, `normalize_titles.py`, `optimize_storage_images.py`, `blog_featured.py`), la función `amazon-autofill` de
  Supabase y `.npmrc`. Plantillas de entorno al día.

### Despliegue

- **Web**: `main` en `b96caba` (release #237), publicada a las 8:27. Recorrido con navegador en móvil y escritorio sin errores.
- **NAS**: share en `b96caba`. Recreados `buenchollo-api` y `buenchollo-scheduler` con la misma imagen, y `buenchollo-whatsapp` con la suya reconstruida.
  Sin migraciones: Alembic sigue en `20261223180000`.
- **Comprobado**: WhatsApp lleva más de 60 min conectado sin cortes, cada chollo sale una sola vez en cada red y la clave de Awin ya no aparece en los registros.
- **Vuelta atrás**: share en `181779e`, imagen `buenchollo-api-buenchollo-whatsapp:antes-236` y recrear los tres contenedores.
- **Visto al desplegar**: Instagram pidió una foto mientras la API arrancaba, falló ese intento y la publicó en el siguiente. Es lo esperable al recrear la API.
- **Falta**: que el dueño regenere las claves de la TD-114.

## 2026-12-24 · Documentación al día (#236)

- **Una sola fuente por tema**: la lista de módulos vive en `CLAUDE.md` y la de decisiones, en [`docs/adr/00-index.md`](docs/adr/00-index.md);
  el resto enlaza. `AGENTS.md` remite a `CLAUDE.md`. Fuera las cifras de pruebas: la autoridad es la CI.
- **Corregido lo que ya no era cierto**: vuelta atrás de la publicación automática (un `alembic downgrade` habría borrado tablas de otras
  funciones), cascada de la IA hasta OpenAI, validación local del JWT, CORS en producción, límites de peticiones, variables de entorno que faltaban
  y estados de varias decisiones.
- **TD-70 cerrada**: el turno de llamadas a Amazon es común a todos los procesos desde la #208 ([ADR-032](docs/adr/ADR-032-buscar-en-otras-tiendas.md)).
- **TD-38 (a) cerrada**: el aviso de hidratación del menú lateral se resolvió con la #214.

## 2026-12-24 · La tarjeta vuelve a decir «Ahorras X €» también con PVP recomendado (#239, desplegado a las 10:50)

- Lo pidió el dueño: «X € menos que el PVP» era tan largo que la etiqueta encogía y apenas se veía el ahorro. Ahora es idéntica a la de las manuales.
- Es solo la imagen. Siguen igual «PVP RECOMENDADO» sobre el precio tachado, el descarte de inflados y el texto con precio, que conserva
  «X € menos que el PVP». Sin migración ni ajustes.
- **Comprobado**: la primera con PVP recomendado (11:00, «Ahorras 16,89 €») se lee bien y salió una sola vez en Telegram y otra en Instagram. En Facebook y
  WhatsApp no tocaba, por el cupo de lo automático; usan la misma imagen.

## 2026-12-23 · Los chollos manuales necesitan un 10 % de descuento (#232, desplegado el 24 a las 0:31)

- **Problema**: el POCO F9 Pro de las 21:00 salió con «-0 %» y «Ahorras 0,09 €» (619,90 € frente a 619,99 €). El dueño pidió rechazar todo lo que no
  llegue al 10 %. De las 730 manuales publicadas, 14 no llegaban.
- **Cambio**: se comprueba al publicar (también solo en la web), programar, editar o mover, y otra vez con el precio actual antes de la hora. Si no llega, no sale en ningún sitio y
  el motivo queda en el calendario y en un aviso al canal Admin, nunca en el principal. La tarjeta y el texto nunca anuncian un 0 %. El porcentaje se calcula en un solo sitio, `app/core/discount.py`.
- **Revisión diaria**: usa el mismo 10 % para devolver una oferta a la web (antes, 5 %). El campo «Descuento mínimo para reactivar» desaparece del panel.
  Lo que ya está activo no se retira.
- **Desplegado**: release #233, `74ff37c`; web, API y scheduler, sin migraciones. Copia previa: `bct-prod-20261223T232742Z.dump`. Guía: [`MENSAJERO-SERVICIO.md`](docs/guides/MENSAJERO-SERVICIO.md).

## 2026-12-23 · Los chollos manuales salen directos al canal principal (#230, desplegado el 24 a las 0:16)

- **Problema**: el panel proponía el canal Admin, por el bot, y el dueño reenviaba a mano para conservar los iconos. Con el mensajero ya no hace falta.
- **Cambio**: el panel propone el canal principal por su tipo (`kind` en `GET /v1/telegram/channels`) y enseña el destino junto a los botones, también
  al editar una programación. Admin sigue disponible y cada programación conserva su canal. Cierra la TD-96.
- **Corregido al revisar el recorrido**: si el precio cambiaba antes de la hora, el texto escrito a mano se sustituía siempre por uno genérico, sin sus
  etiquetas (ahora solo si puede llevar un precio, ahorro o porcentaje viejos); un texto de más de 1024 caracteres con foto se dejaba programar y luego el bot no podía enviarlo; un enlace corto (`link.amazon`) no se
  reconocía como el mismo producto al evitar repeticiones.
- **Comprobado** en el canal privado de prueba, con un texto escrito a mano: texto, iconos, formato, enlaces y foto, sin remitente.
- **Ya programadas**: `scripts/manuals_to_main.py`, con simulación, copia y vuelta atrás. Guía: [`MENSAJERO-SERVICIO.md`](docs/guides/MENSAJERO-SERVICIO.md).
- **Desplegado**: release #231, `08ea9ed`; web, API y scheduler, sin migraciones. Copia previa: `bct-prod-20261223T231333Z.dump`.
- **Pasadas al principal**: las 13 pendientes, del 24 a las 8:00 al 25 a las 14:00. En ellas solo cambió el canal.
- **Por comprobar**: la primera manual real por este camino, el router TP-Link del 24 a las 8:00.

## 2026-12-23 · Publicación automática en marcha

- La puso en marcha el dueño a las **19:52**, tras ver las muestras. Lleva la #188, #200, #209, #220 y #222, y sale por el mensajero (#204).
- **Primero**: 20:15, JBL Wave Beam 2, una vez en el canal principal, con ficha completa. Facebook a las 20:18, Instagram a las 20:22 y WhatsApp a las 20:24.
- **Hasta medianoche**: 11 automáticos, uno por hueco, ninguno repetido y sin fallos; en las tres redes salieron todos salvo la impresora Epson en
  WhatsApp, que quedó en cola: esa cola saca primero lo más nuevo.
- **Redes**: con uno cada 15 minutos se llega al tope diario automático (30 en Facebook, 30 en WhatsApp, 45 en Instagram). Al llegar, los
  automáticos siguen saliendo en Telegram y la web; lo manual no se frena.

## 2026-12-23 · Más catálogos en «Buscar en otras tiendas» (#221, desplegado; Samsung y Carrefour activas)

- **Desplegado** (release #226, `594e273` en `main`): API y scheduler reiniciados a las 19:28, sin migraciones (sigue `20261223180000`).
- **Activas**: Samsung a las 19:33 (807 productos) y Carrefour a las 19:48 (75.107), con `STORE_SEARCH_AWIN_ADVERTISERS=124624,21707,25399`.
  La base de datos pasó de 73 a 126 MB; se esperan unos 190 tras las renovaciones diarias.
- **Comprobado en la web**, en móvil y escritorio: aviso solo en Carrefour, envío, fecha y enlaces con nuestro identificador.
- **Vuelta atrás**: quitar el id de la variable y recrear `buenchollo-api` (runbook, § 9 bis). Código: `1fb83cf`. Copia previa:
  `bct-prod-20261223T182319Z.dump`.

- **Estado real de las altas**: aprobadas Samsung, Carrefour y Xiaomi; PcComponentes, pendiente; AliExpress, rechazada; Alternate y
  Powerplanet no constan como solicitadas; Tradedoubler no da ningún catálogo. Tabla en el
  [runbook](docs/guides/AFFILIATE-ACTIVATION-RUNBOOK.md).
- **Xiaomi**, fuera hasta confirmar que admite comparadores.
- **Carrefour**: cada artículo avisa «Disponibilidad y envío por confirmar en la tienda» (`STORE_SEARCH_UNCONFIRMED_ADVERTISERS`). Se guarda solo
  lo necesario para comparar: 117 MB fijos en vez de 204, con los mismos productos.
- **Búsquedas genéricas** («lavadora», «ipad»): antes el producto que sus recambios, también en Coolmod. Las exactas y las de accesorios, igual.
- **Corregido en revisión**: ya no se dice que una tienda no tiene algo si no se ha podido mirar todo; «galaxy watch ultra» no enseña móviles; un
  catálogo que llega vacío no borra el bueno; se reconocen «recondicionado», «seminuevo» y «segunda mano».
- **Código**: capacidad y categoría de Samsung, sin correas ni seguros; envío a la vista y contado al ordenar; tope de 10 lecturas por
  búsqueda; los accesorios caros ya no tapan la consola; las consultas simultáneas se comparten entre catálogos.

## 2026-12-23 · Un fallo de la base de datos ya no descoloca a los programadores (PR #217, desplegado a las 19:11)

- **Problema**: al fallar la BD se seguía usando la sesión rota. En WhatsApp se perdía el registro con su identificador; una programación
  no quedaba en error ni avisaba, y en el resumen nocturno se quedaban sin correo los usuarios siguientes. Reproducidos los tres con
  PostgreSQL real.
- **Arreglo**: primero se deshace la transacción y después se registra, con el identificador. Los demás siguen.
- **Sin duplicados ni falsos «publicado»** (sobre la #204): si consta que salió en Telegram y no se pudo guardar, queda como publicada, con el
  motivo y un aviso. Si consta que no salió, acaba como tal: error, choque o de vuelta a la cola. Si está en duda, sigue en duda y
  decide el registro de envíos ([ADR-031](docs/adr/ADR-031-mensajero-telegram.md)). Lo que consta se recuerda en memoria: si el scheduler se
  reinicia justo entonces, también queda en duda.
- **Cambio de comportamiento**: si la BD falla antes de enviar, la programación manual queda en error y avisa. Antes se reintentaba sola.
- **WhatsApp** (TD-103 cerrada): solo se repite si consta que no llegó a la pasarela. Si la conexión se corta con la petición ya en camino,
  no se repite: se da por publicada y se avisa para mirar el Canal. Si se pierde la respuesta de la BD al reservar, sale en un paso
  posterior en vez de darse por publicada. Una caducada a mitad de envío ya no se anuncia como «no publicada», y la que la BD no deja
  cerrar no frena la cola más de una hora.
- **Quitafondos** (TD-102 cerrada): lee y descarta el cuerpo de lo que rechaza, a trozos de 64 KB, hasta 100 MB y con un tope de tiempo. Antes,
  con una foto de más de 20 MB la conexión se cortaba y, en Windows o con `http.client`, el motivo no llegaba; `requests` en Linux, que es
  lo que usa producción, ya lo recibía.
- **Despliegue** (release #225, `1fb83cf`): share actualizado y reinicios de `buenchollo-scheduler` (19:11:23) y `buenchollo-rembg` (19:11:37). La API no se
  reinició: ya llevaba la #222 y no usa este cambio. Sin migración, dependencias ni cambios de `.env`.
- **Comprobado**: salud, contenedores sin reinicios, registros sin errores, quitafondos con su tope de 1000 MB y un recorte de prueba correcto con cada modelo.
  La programada de las 20:00 salió una sola vez en Telegram (20:00:05) y una en el Canal de WhatsApp (20:04:00).
- **Sin comprobar en producción**: el propio fallo de la BD, que solo se ha provocado en las pruebas con PostgreSQL real.
- **Vuelta atrás**: en `develop`, revertir `1fc5b6c` (#224, solo pruebas de este cambio) y después `34eef5d`; pasarlo a `main`, actualizar el share y repetir los
  dos reinicios. Comprobado: solo choca `PROJECT_STATUS.md`. No sirve volver el share a `7357d1c`: quitaría también la #221. Sin migración que deshacer.

## 2026-12-23 · El porcentaje de descuento va solo, sin «sobre PVP» (PR #222, desplegado a las 18:19; release #223, `7357d1c`)

- Lo pidió el dueño: el añadido hacía menos legible la insignia de las automáticas. Ahora es idéntica a la de las manuales.
- Quitado también del resumen y la imagen semanales, «Top de la semana» de la web, el título para buscadores y el RSS.
- Siguen igual «PVP recomendado» en el precio tachado, «X € menos que el PVP» y el descarte de inflados. Sin migración ni ajustes.

## 2026-12-23 · Publicación automática: no van seguidos dos del mismo tipo (PR #220, desplegado a las 18:19; release #223, `7357d1c`)

- **Por qué**: podía salir una automática de auriculares justo antes de una manual de auriculares de otra marca. Solo se miraba hacia atrás, y
  por categoría y marca, no por tipo de producto.
- **Ahora**: al ordenar la cola se evita primero el tipo y después la categoría de lo último publicado y de la manual siguiente, si no cabe otra
  automática en medio. Sin alternativa, sale igual. Los filtros y las manuales no cambian.
- **Dos huecos hacia atrás**, también cerrados: fichas del mismo tipo guardadas en otra categoría, y textos que cambian el tipo después de elegir.
- **Carga**: una consulta más de una fila, solo cuando toca elegir. Sin migración ni ajustes nuevos.

## 2026-12-23 · Mensajero de Telegram: iconos animados en el canal principal (PR #204, desplegada y encendida el 2026-12-23)

- **Por qué**: un bot pierde los iconos animados en un canal; la cuenta Premium del dueño, no. La prueba real salió bien.
- **Qué hace**: el servicio `buenchollo-mensajero` publica en el canal principal lo automático, lo programado y lo del panel. Si no puede, publica
  el bot sin animación, y nunca los dos ([ADR-031](docs/adr/ADR-031-mensajero-telegram.md)).
- **Panel**: publicar en el principal algo que salió hace menos de 10 minutos pide confirmación. Solo con el interruptor encendido.
- **Instalar**: [`MENSAJERO-SERVICIO.md`](docs/guides/MENSAJERO-SERVICIO.md). Migración `20261223180000` (una tabla nueva). `TELEGRAM_RELAY_ENABLED`, apagado por defecto.
- **Envíos dudosos**: el mensajero los busca en el canal y nunca los repite. Si a los 10 minutos no se ven, marca en el panel y un solo aviso privado,
  también lo automático. Mientras tanto ese producto no sale por ninguna vía. Una programada del dueño solo cuenta como publicada si consta que salió.
  Cierra TD-84. Se quitó la repetición automática: tres revisiones seguidas encontraron fallos en ella.
- **Desplegado** el 2026-12-23 (release #219, `99fd44d`): API y scheduler recreados a las 17:16 con el interruptor apagado y, comprobado que el
  mensajero respondía, otra vez a las 17:18 con él encendido. Migración `20261223180000`, health en 200, 0 errores y las 17 manuales pendientes
  intactas. El canal principal va por el mensajero (`9c115a9`) y Admin, por el bot. Copia de la BD de las 16:43.
- **Vuelta atrás**: apagar el interruptor. Para volver al código anterior (`92c7973`), antes `alembic downgrade 20261223150000`.
- **Primer envío real**: 20:15, JBL Wave Beam 2 (mensaje 3578), una sola vez, con iconos animados, sin reenvío ni firma.
- La vista web de Telegram enseña `&amp;amp;` en los enlaces de texto, también en canales ajenos: es suyo, el enlace enviado es correcto.

## 2026-12-23 · Web: el servidor ya no guarda datos entre visitas (PR #214, desplegada el 2026-12-23; cierra TD-95)

- **Problema**: el `QueryClient` y el «Top de la semana» se guardaban en variables de módulo, que en el Worker comparten todas las visitas. El
  HTML podía salir con datos viejos, por ejemplo la lista del blog sin el último artículo, y React daba el error #418.
- **Sin mezcla de datos de usuarios**: en el servidor solo se guardaban datos públicos. Allí no hay sesión, y el perfil, los avisos, los votos y
  el panel los pide el navegador.
- **Arreglo**: `getRouter()` crea un `QueryClient` por petición y lo pasa en el contexto del router; en el navegador hay uno por pestaña. El
  «Top de la semana» solo se guarda en el navegador.
- **React #418**, otras dos causas: el botón de tema se pintaba oscuro en el servidor y claro en el navegador, y «hace N min» o «comprobado hace
  N h» se calculaban dos veces, con horas distintas.
- **Pruebas**: `npm run test:e2e:prod` pasa los E2E sobre la compilación de producción en wrangler, con `ssr.spec.ts` (también en CI).
- **Desplegado** el 2026-12-23 a las 16:27 (release #218, `92c7973`): solo la web. Portada, blog, explorar y una ficha, en móvil y escritorio, sin
  errores en la consola: el #418 ya no sale.

## 2026-12-23 · Blog: carrusel de destacados (PR #212, desplegada el 2026-12-23)

- **Problema**: el destacado de arriba era también el último publicado y salía repetido justo debajo. Había 7 destacados porque el publicador
  copiaba la marca de la ficha de Drive.
- **Cambio**: carrusel de 4 artículos elegidos por la API (los marcados a mano y, para completar, los mejores fuera de la primera página), que
  no se repiten en la lista. El publicador ya no marca destacados. Marcar la casilla no cambia «Actualizado el». Guía:
  [`BLOG-CARRUSEL.md`](docs/guides/BLOG-CARRUSEL.md).
- **Desplegado** el 2026-12-23 a las 16:16 junto con la #209 y la #211 (release #216, `1fb0103`, CI completo en verde): share en `main`
  por fast-forward y reinicio de `buenchollo-api` y `buenchollo-scheduler`. Sin migración (sigue `20261223150000`), dependencias ni cambios de
  `.env`. Health en 200 y sin errores nuevos en los registros. La
  compilación de Cloudflare de ese commit falló en `main` y en `develop` no; el código compila en local y la causa no se conoce. La web salió
  a las 16:27 con la siguiente subida (#214).
- **Destacados antiguos**, con `scripts/blog_featured.py` (de un solo uso, ya borrado; está en el historial de git) después del reinicio: 6 marcas
  automáticas retiradas; la segunda pasada no encuentra nada que cambiar y las fechas de edición siguen igual.
- **Vuelta atrás** de las tres: share a `0c8af48` y los mismos reinicios, sin tocar la migración. La web, volviendo a la versión anterior en
  Cloudflare. Las marcas de destacado se deshacen aparte, con `--undo` y su copia.

## 2026-12-23 · Blog: un artículo programado que falla no frena a los demás (PR #211, incluida en la #212, desplegada el 2026-12-23)

- **Programador**: si la BD rechazaba publicar un artículo, el registro del error leía su `id` ya caducado, saltaba `MissingGreenlet` y se
  deshacía la pasada entera: ninguno de los vencidos salía, y se repetía cada vez. Ahora los demás se publican y el error queda con su `id`.
- **Fecha de edición**: archivar, programar o volver a publicar conserva la fecha que hay en la BD al escribir, no la que se leyó. Así no se
  pierde la de una edición guardada a la vez.
- **Pruebas**: las dos cosas, con PostgreSQL real.
- **Desplegado** con la #212.

## 2026-12-23 · Publicación automática: «PVP recomendado» e inflados fuera (PR #209, desplegada el 2026-12-23)

- **Por qué**: casi todos los precios «antes» de la cola eran el recomendado de Amazon, y varios no se habían cobrado nunca desde que los
  seguimos.
- **Precio anterior**: «PVP recomendado» salvo que conste que se cobró; los que el historial desmiente se descartan. Reglas en
  [`PUBLICACION-AUTOMATICA.md`](docs/guides/PUBLICACION-AUTOMATICA.md). Sin migración ni ajustes nuevos.
- **Muestras**: las de los últimos 7 días cuentan como publicadas también en marcha, con sus variantes.
- **Mensaje**: el enlace lleva el icono de Amazon de los manuales, la insignia no tapa el producto y los packs dicen sus unidades si no hay dudas.
- **Tras la revisión**: un inflado ya no vuelve a entrar en la segunda búsqueda del día, no se inventan unidades, una muestra rechazada por
  Telegram no cuenta y la imagen semanal decía «sobre PVP» (quitado en la #222). Lo que queda: TD-101 y TD-102.
- **TD-92 cerrada**: el cliente de IA asíncrono no se cerraba y el recolector lo cerraba en la tarea siguiente («Event loop is closed»).
  Venía de la #188. Reproducido en local y con prueba de regresión.
- **Desplegado** con la #212, en modo prueba. En marcha desde las 19:52 del mismo día.
- **Vuelta atrás**: la de la #212; los valores nuevos de `price_reference_type` no afectan al código antiguo.

## 2026-12-23 · Buscar en otras tiendas (fase 2 del comparador, PR #208, desplegada el 2026-12-23)

- **Qué es**: en `/explorar`, un botón consulta Amazon y el catálogo de Coolmod. Destacado si no tenemos el producto y discreto si hay
  resultados. Nunca se lanza solo. Decisiones y topes en [ADR-032](docs/adr/ADR-032-buscar-en-otras-tiendas.md).
- **Amazon compartido**: turno común entre procesos, 150 búsquedas al día y prioridad para las publicaciones.
- **Desplegado** el 2026-12-23 a las 15:11 (release #213, `0c8af48`, CI completo en verde). Copia previa `bct-prod-20261223T132440Z.dump`
  (4,9 MB, 79 tablas con datos, leída entera). Migración `20261223150000` antes que el código, share en `main` y reinicio de `buenchollo-api`,
  `buenchollo-scheduler` y `buenchollo-db-backup`: 55 s en total. Sin dependencias ni cambios de `.env`.
- **Comprobado en la web**, a 375 y 1280 px, con siete búsquedas: modelo exacto, amplia, consola, reacondicionado y sin resultado. Con llamada
  a Amazon tardan entre 1,5 y 2 s; desde la caché, unos 0,7 s. El catálogo de Coolmod (13.601 filas) responde en 0,3-0,6 s.
- **Precios contrastados**: cinco de Amazon, iguales. De cuatro de Coolmod, tres iguales y uno 3 € más caro en su web; el Sony salía agotado y ya
  había. Es el retraso conocido del catálogo, que tenía 31 h.
- **Tablas nuevas**: con la clave pública no devuelven nada. El clic de prueba se contó una vez y se borró.
- **Tareas con el código nuevo**: salieron bien la búsqueda automática de las 15:37 (6 búsquedas, 23 candidatos) y la publicación
  programada de las 16:00.
- **Apagado**: `STORE_SEARCH_ENABLED=false` en el `.env` del NAS y reiniciar la API.
- **Vuelta atrás completa** (solo válida mientras no se instaló nada posterior): con el código nuevo aún en el share,
  `alembic downgrade 20261222180000`; después, share a `6f74ab1` y los mismos
  reinicios. Sin el downgrade, la API antigua no arranca. La web, volviendo a la versión anterior en Cloudflare.
- **Migración posterior**: la `20261223180000` (PR #204) va detrás de la de esta PR.
- **Fase siguiente**: proveedor de precios de pago, pendiente de la cuenta del propietario.

## 2026-12-23 · Blog: «Actualizado el» solo si hubo una edición (PR #206, desplegada el 2026-12-23)

- **Problema**: salía en todos los artículos, también en los nunca editados. Al publicar, `updated_at` y `published_at` se guardaban con unas
  décimas de diferencia y la web las comparaba exactas.
- **Arreglo**: al publicar, a mano o programado, se guarda la misma fecha en las dos. Archivar y volver a publicar tampoco cuenta como edición.
  La web solo enseña la fecha si es posterior a la publicación, y los datos para buscadores y el sitemap usan esa misma regla
  (`src/lib/blogDates.ts`). Vale también para los artículos anteriores.
- **Desplegado** el 2026-12-23 a las 13:24 junto con la #205 (release #207, `6f74ab1`, CI completo en verde): share en `main` por fast-forward y
  reinicio de `buenchollo-api` y `buenchollo-scheduler`. Sin migración, dependencias ni cambios de `.env`. Health en 200 y sin errores en los
  registros. La web se publicó unos minutos después.
- **Fechas corregidas**: las 21 que habían cambiado las visitas, con `backups/fechas-20261223/corregir_fechas.py` (simulación, copia y deshacer).
  17 recuperadas de las copias y 4 con la fecha de publicación, por falta de datos: cargadores GaN, cámaras para coche, capturadoras HDMI y
  gafas de realidad virtual. Copia: `backups/fechas-20261223/copia-20261223T122539.json`.
- **Comprobado en la web**, a 375 y 1280 px: ocho visitas reales sumaron y ninguna cambió la fecha. Solo los artículos editados muestran
  «Actualizado el», y los datos estructurados y el sitemap dan la misma fecha.
- **Vuelta atrás**: share a `c91872f` y los mismos reinicios. La web, volviendo a la versión anterior en Cloudflare.

## 2026-12-23 · Blog: las visitas ya no cambian «Actualizado el» (PR #205, desplegada el 2026-12-23)

- **Problema**: el contador de visitas del artículo hacía saltar el `onupdate` de `blog_posts.updated_at`. La web («Actualizado el»), los datos
  para buscadores y el sitemap daban como fecha de edición la de la última visita. Pasaba en los 21 artículos publicados con visitas, de 32.
- **Arreglo**: la suma de la visita conserva `updated_at`. Una edición real la sigue cambiando. Prueba de las dos cosas con PostgreSQL real.
- **Desplegado** con la #206; las fechas ya alteradas se corrigieron después. Lo mismo en las fichas de chollos, sin tocar: TD-93.

## 2026-12-23 · Publicación automática: la prueba elige como en marcha y sin casi iguales (PR #200, desplegada el 2026-12-23)

- **Por qué**: la segunda muestra de la prueba iba a ser el mismo POCO en otro color y después tres monitores Lenovo. La prueba ordenaba
  solo por puntuación.
- **Prueba**: usa el mismo código de selección que en marcha y cuenta las muestras ya enviadas.
- **Casi iguales**: como mucho uno de la misma marca y tipo de producto cada 24 h (`AUTOPILOT_SIMILAR_HOURS`), contando lo manual, que
  nunca se bloquea. Criterio y fallos conocidos en [`PUBLICACION-AUTOMATICA.md`](docs/guides/PUBLICACION-AUTOMATICA.md).
- **Desplegado** el 2026-12-23 a las 10:16 (#200 → `develop` `fbee918`, #201 → `main` `c91872f`, CI completo en verde): copia previa
  `bct-prod-20261223T085236Z.dump`, share en `main` por fast-forward y reinicio de `buenchollo-api` y `buenchollo-scheduler`. Sin
  migración (sigue `20261222180000`), dependencias ni cambios de `.env`. Health en 200, sin errores nuevos y sin salir del modo prueba.
  Vuelta atrás: `b99639f` y los mismos reinicios.

## 2026-12-23 · Sustituto de `gpt-4o` (PR #197, desplegado; cierra TD-75)

- **Por qué**: OpenAI apaga `gpt-4o` el 2027-01-14. Sin el cambio, fallarían el respaldo de los modelos gratuitos y el motor «OpenAI» del panel.
- **Cambio**: `OPENAI_MODEL` pasa a valer `gpt-6-luna` por defecto, el sustituto que indica OpenAI. Se sigue cambiando por `.env`; el del NAS no
  lo define, así que basta con desplegar. El cliente adapta también los parámetros cuando OpenAI es el motor directo (`AI_BASE_URL` vacío): con
  el modelo nuevo, OpenAI habría rechazado esas llamadas.
- **Comparado con llamadas reales** (3 chollos, 4 tipos de texto, 12 llamadas por modelo, sin publicar nada): mismas categorías y textos de
  calidad parecida, con respuestas de 1 a 3 s. Coste de las 12: 0,033 USD con `gpt-4o` y 0,0016 USD con `gpt-6-luna`, unas 20 veces menos.
- **Desplegado** a las 8:52 (release #198, `b99639f` en `main` y en el NAS): share por fast-forward y `docker restart buenchollo-api
  buenchollo-scheduler`, sin cambios de `.env`. `/health` y `/health/ready` 200 y `gpt-6-luna` efectivo en los dos contenedores. Llamadas reales
  desde la API, sin publicar: respaldo con la pasarela inaccesible, texto de Telegram y ficha con el motor «OpenAI», las tres correctas.
- **Vuelta atrás**: share a `23f69df` y el mismo reinicio. Solo sirve hasta el 14 de enero.
- **Pendiente**: TD-87 a TD-89, anteriores a este cambio.

## 2026-12-23 · Buscador tolerante y búsquedas sin resultado (PR #191, fase 1 del comparador, desplegado)

- **Búsqueda**: todas las palabras en cualquier orden, sin distinguir tildes, sobre título y marca. Números y modelos exactos (8 GB no es
  16 GB, S24 no es S25). Erratas solo cuando no hay ninguna coincidencia exacta en el catálogo.
- **Demanda**: lo que se busca y no existe se cuenta en `search_misses` (texto, día y veces), sin identificadores y durante 90 días.
  Consulta en [ADR-030](docs/adr/ADR-030-buscador-tolerante.md). La política de privacidad lo explica.
- **Límites**: 60 búsquedas por texto al minuto por IP y las búsquedas sin resultado, fuera de la copia de seguridad. Pendiente: TD-86.
- **Migración** `20261222180000` (`deals.search_text` y `search_misses`), detrás de la `20261222120000`: aplicar **antes** que el código.
- **Desplegado** el 2026-12-23 (release #196, `23f69df`, CI completo en verde):
  - Copia previa `bct-prod-20261223T072531Z.dump` (4,8 MB, 79 tablas con datos, las 862 fichas). A las 8:29, share a `main`, migración en unos 4 s
    sin bloqueos y `docker restart buenchollo-api buenchollo-scheduler`; `/health/ready` 200 a las 8:29:46. También `buenchollo-db-backup`,
    para que tome su script nuevo.
  - Búsquedas con el catálogo real, antes → después: «auriculares sony» 0 → 4, «auricualres sony» 0 → 4, «teclado logitech» 0 → 5, «raton logitech» 0 → 8,
    «cargador 65w» 0 → 3. «galaxi s25» encuentra el S25 de 512 GB y «s25 256gb» no lo enseña.
  - Tiempos en el NAS (mediana de 5): listado 545 ms, búsqueda 544 ms, con errata 602 ms, sin resultado 416 ms. En la BD, 1,7 ms.
  - `search_misses` registra una vez cada texto y ni `anon` ni `authenticated` ven filas. Borradas solo las 9 de prueba.
  - Comprobado a las 10:07, sin tocar nada: la programación de las 10:00 salió bien (web y Telegram), igual que las muestras automáticas de
    las 8:41, 9:11 y 9:41. Los dos errores `Event loop is closed` del scheduler no afectaron a ningún envío: TD-92.
  - **Vuelta atrás**: hay releases posteriores (#198 y siguientes), así que lo normal es revertir la #191 con una PR. La base de datos puede
    quedarse como está: el código anterior funciona con el esquema nuevo. Si se quiere deshacer la migración, `alembic downgrade
    20261222120000` **antes** de quitar su fichero, y después reiniciar la API y el scheduler.
- **Fases siguientes**: Amazon y Coolmod; proveedor de precios, tras su prueba.

## 2026-12-23 · Publicación automática de chollos (PR #188, desplegada apagada el 2026-12-23)

- **Qué es**: busca chollos en Amazon, los filtra, redacta el texto con `gpt-6-luna` y los publica en el canal principal, la web y las
  redes, de 8:00 a 24:00. **Se instala apagada** y se maneja en `/admin/automatico` (apagado, prueba, en marcha). [ADR-029](docs/adr/ADR-029-publicacion-automatica-chollos.md);
  desplegar, probar y volver atrás: [`PUBLICACION-AUTOMATICA.md`](docs/guides/PUBLICACION-AUTOMATICA.md).
- **Qué mejora en lo manual**: la reserva se guarda antes de enviar, así que una caída a mitad de envío no repite el mensaje (**cierra
  TD-56**), y un error pasajero de Amazon se reintenta hasta 30 min.
- **Telegram**: si no se sabe si la foto llegó, ya no se reenvía por URL ni como texto. Podía salir dos veces.
- **Revisión independiente**: una automática no cambia una ficha existente hasta que sale; la tarjeta se genera antes de reservar; se
  vuelve a comparar el vendedor al publicar; sin avisos falsos de parada; la cola solo se lee cuando toca publicar.
- **IA**: el cliente común ya admite `gpt-6-luna`, el modelo por defecto desde la #197.
- **Migración** `20261222120000`, solo añade, con `lock_timeout` de 3 s. Sin dependencias nuevas ni cambios de `.env` obligatorios.
- **Desplegado** el 2026-12-23 a las 3:03 (#188 → `develop` `646b2dc`, #195 → `main` `6b0e084`, CI completo en verde): copia previa
  `bct-prod-20261223T015633Z.dump` (5 MB, 76 tablas), share en `main` por fast-forward y reinicio de `buenchollo-api` y
  `buenchollo-scheduler`, sin reconstruir. Alembic `20261222120000` (head), `/health` y `/health/ready` en 200, y 0 llamadas a Amazon
  tras la primera pasada de búsqueda, con el modo apagado.
- **Primera manual con el código nuevo** (8:00): un solo envío a Telegram y uno a cada red, con `claimed_at` y sin errores.
- **Pendiente**: pasar por el modo prueba y, con el visto bueno del propietario, ponerla en marcha.

## 2026-12-22 · Recorte de productos blancos (PR #187, desplegado el 2026-12-23)

- **Síntoma**: al QNAP TS-233 y a otros productos les faltaba parte de la foto en el blog. De 75 fotos del publicador, 22 estaban claramente
  mal y 4 con fallos leves; 7 de esas 26, en artículos programados.
- **Causa**: isnet da por fondo partes del producto (la carcasa de 248-254 sobre fondo 255, pero también cristal negro y pantallas), nada lo
  comprobaba, y el lienzo aplicaba la transparencia varias veces, lo que oscurecía el interior.
- **Cambio**: `cutout.py` contrasta lo que quita el modelo con el color del fondo y, si falta producto, rehace el recorte o usa la foto entera
  en tarjeta clara. También va a la tarjeta si el borde saldría a escalones. Con las 74 fotos que tienen original en Amazon: 50 con
  el contorno de siempre, 21 rehechas y 3 en tarjeta (TS-233, Deco BE65 y Thunrlge).
  Validado sin reajustar con otras 40 fotos de la cola: 27 normales, 8 rehechas y 5 en tarjeta; una sale algo peor (Fanttik E1 Max).
  Cuatro de las 75 siguen con defectos visibles (Ecowitt, RingConn, RENPHO con pantalla grande y Sainlogic).
- **Quitafondos**: `buenchollo-rembg` pasa a un proceso por máscara (`scripts/rembg_server.py`) con tope de 1000 MB. Medido en el NAS: 795 MB
  de pico y menos de 20 MB en reposo; antes ocupaba unos 2 GB entre RAM y swap. Si falla, la pasada se para sin borradores y con un aviso.
- **Herramienta**: `blog_autopublish.py recut` rehace los publicados y programados con simulación, copia y vuelta atrás.
- **Dependencia nueva**: `numpy==2.4.6` (hay que reconstruir la imagen). Los modelos pasan al volumen (`U2NET_HOME`).
- **Desplegado** el 2026-12-23 con la #189 (release #192, `316f729`; CI completo en verde en `develop` y en la PR). A la 1:44 se recrearon API,
  scheduler y rembg con imágenes nuevas. `/health` y `/health/ready` 200, los seis contenedores en marcha, tope de 1000 MB aplicado y una máscara
  con cada modelo (isnet 16,7 s, u2net 8,8 s). Memoria disponible del NAS: de unos 1,0 a 2,0 GB. Pasada de las 2:40 sin errores, pero
  sin artículo que montar: el montaje con el código nuevo aún no se ha visto en producción.
- **Fotos rehechas**: 26 en 16 artículos (13 publicados y 3 programados), de 1:49 a 2:23, tras simular 58. Sin diferencias visibles con las comparativas
  aprobadas. Comprobado en la base de datos que no cambiaron texto, estado ni fechas, y en la web pública (escritorio y móvil) que los 13
  publicados cargan las nuevas. Planes, originales y copias en `buenchollo-api/backups/recut-20261223-1` a `-14`.
- **Vuelta atrás**: fotos, `recut --dir backups/recut-20261223-<n> --undo` por cada tanda. Código, share a `8768db4`, imágenes `:antes-pr187`
  de API y scheduler etiquetadas como `:latest` y `up -d` de los tres contenedores con el compose anterior.
- **Pendiente**: TD-82 y TD-83, menores.

## 2026-12-22 · Publicador del blog: la IA caída ya no crea borradores ni enlaza accesorios (PR #178 y #183, desplegado)

- **Causa**: OpenAI apagó `gpt-5-nano` el 2026-12-11 (`HTTP 404 model_not_found`). La cola estaba programada hasta el 21-dic, así que
  el publicador no lo usó hasta el 22-dic a las 0:40: 29 borradores y 1 carpeta sin Markdown en 10 pasadas.
- **Aplicado en el `.env` del NAS** (copia previa en `backups/`): `BLOG_AUTOPUBLISH_AI_MODEL` y `BLOG_AUTOPUBLISH_WRITER_MODEL` a
  `gpt-6-luna`, el modelo de texto más barato de la cuenta. La pasada de las 10:40 programó «Estaciones meteorológicas WiFi» para
  las 21:00; se corrigió a mano un sustituto inadecuado (medidor de CO₂ → la Netatmo original, que sí está en Amazon.es).
- **API** (`blog_autopublish`): un fallo general de OpenAI (404, 401, 403, cuota, 5xx, red) para la pasada sin borradores ni gastar la
  cola, con un solo aviso y el motivo real, también tras un reinicio o con dos procesos. Comandos `requeue` y `restore` para
  devolver a la cola borradores que nadie ha editado (lo demuestra el `xmin` de PostgreSQL), con copia verificada. El sustituto
  tiene que ser del mismo tipo de producto: una única categoría dominante en Amazon, o no hay sustituto (12 de 70 temas de la cola). Con menos de 2 válidos, el borrador conserva todo el texto y el aviso lo dice. Sin migraciones ni dependencias.
- **Accesorios** (PR #183): una fuente «compatible con WORX M700» y un estuche «para Razer …» se tomaban por el producto. Ya no
  pasan como coincidencia exacta ni como sustitutos; en los artículos cuyo tema es un accesorio no se descartan. Medido con 269
  productos de la cola: en los originales solo se descartan accesorios; en los sustitutos, 4 de los 17 descartados eran localizadores buenos.
- **Libros** (PR #189, desplegado el 2026-12-23): para «DWARF 3» ganaba una guía de usuario al telescopio. La búsqueda descarta lo que Amazon clasifica
  como libro, audiolibro, música, película, software o tarjeta regalo.
- **CI**: vite 7.3.8 por un aviso crítico (#181) y excepción autorizada de un aviso de Pillow sin corrección (#182, TD-76).
- **Desplegado** el 2026-12-22, con el CI completo en verde y sin migraciones (Alembic sigue en `20261210120000`):
  - 17:19 (hora de Madrid), `5d0cf40` (#180), y 18:23, `b66d172` (#184). Share del NAS por fast-forward y `docker restart buenchollo-api
    buenchollo-scheduler`. `/health` y `/health/ready` 200, scheduler en marcha y sin errores tras el reinicio. Vuelta atrás: `5d0cf40`.
- **Recuperación**: los 29 borradores estaban sin editar y volvieron a la cola con copia verificada (`backups/requeue-20261222`).
  A las 18:23, 4 están programados (del 23 al 26-dic), 1 sigue en borrador («Anillos inteligentes»: solo 1 de sus 4 productos está en Amazon.es) y 24
  esperan en la cola. «Monitores Gaming 27"» queda en `error`: su carpeta no trae Markdown.
- **Programados a las 21:00**: 22-dic estaciones meteorológicas, 23 auriculares de conducción ósea, 24 localizadores Bluetooth,
  25 robots cortacésped y 26 enchufes Matter. El publicador sigue con la cola el 27-dic a las 0:40.
- **Corregido a mano, con copia en `backups/`** y sin cambiar fecha ni URL: Netatmo, WORX M700 y Razer Pro Click V2 Vertical (enlazaban
  otro producto o un accesorio); Chipolo POP, SwitchBot Plug Mini y Synology DS224+ (enlazaban un paquete); portada de enchufes; y las
  tablas de webcams, micrófonos y ratones, que salían como texto porque se montaron antes de que el publicador hiciera tablas.
- **Enlaces dudosos, resueltos el 2026-12-23** (copias y vuelta atrás en `backups/enlaces-20261223`): Insta360 Ace Pro 2, Logitech MX Brio,
  SanDisk Extreme, RØDE NT-USB+ y la segunda ficha de DJI pasan a la versión normal y actual. El iPad 11 (reacondicionado) y el MX Mechanical
  Mini (teclado US) llevan un aviso en la ficha: no hay nuevo de 128 GB ni versión española con stock. Thunrlge ya era correcto.

## 2026-12-13 · Menos transferencia de Supabase (PR #176, desplegado)

- **Síntoma**: aviso de Supabase; la organización (este proyecto y Chollorreria) superó los 5 GB del plan gratuito. La gracia acaba el **2027-01-12** y no se repite.
- **Causas** (estimadas; tabla en [ADR-028](docs/adr/ADR-028-presupuesto-transferencia-supabase.md)): sobre todo Chollorreria, que leía su cola entera cada minuto; aquí, las imágenes PNG del blog y el `pg_dump` diario con los feeds de afiliación.
- **Cambios**: copia cada 3 días sin `affiliate_feed_products`; colas de Instagram, Facebook y WhatsApp cada 5 min; imágenes en WebP con caché de un año; `scripts/optimize_storage_images.py` para las ya subidas. Chollorreria: su ADR-012.
- **Sin coste**: no se contrata nada. Plan B si se repite: mover la base de datos al NAS (TD-74).
- **Desplegado** (squash `32ac6a8` en `main`, CI completo y Workers Builds en verde; comprobado en solo lectura el 2026-12-13 a las 21:07 UTC):
  - **NAS**: share en `32ac6a8` y reinicio de `buenchollo-api`, `buenchollo-scheduler` y `buenchollo-db-backup` a las 10:56 UTC. Sin migraciones: Alembic sigue en `20261210120000`. El md5 de los ficheros cambiados que se revisaron (scheduler, colas, publicador del blog y scripts) es igual al de `main`.
  - **Salud**: `/health` 200 con `environment: production` y `/health/ready` 200. Desde el reinicio, ningún `ERROR` en la API ni en el scheduler, y las tres colas al día (17 posts en Instagram, 17 en Facebook y 16 en WhatsApp, todos publicados).
  - **Copia**: `bct-prod-20261213T105646Z.dump` ocupa 4,0 MB, frente a 11,7 MB de la del día anterior; el servicio ya espera al ciclo de 3 días.
  - **Imágenes**: los 8 avatares y 258 de las 269 del blog son WebP (las otras 11, JPEG). Originales en `buenchollo-api/backups/storage-originales-20261213/`.
- **Pendiente**: comprobar en el panel de Supabase que el consumo baja de verdad (TD-74). Todavía no se ha medido.

## 2026-12-10 · Scheduler colgado por el driver de logs de Synology (PR #175, desplegado)

- **Síntoma**: desde las 11:00 UTC no salió ninguna publicación programada, sin ningún error. En `telegram_publications` no hay nada entre las 10:30 y las 14:00 UTC; desde entonces vuelven a salir.
- **Causa raíz**: el driver de logs «db» de Synology Container Manager dejó de leer la salida del contenedor. El hilo que escribía un log se quedó bloqueado con el lock del handler y, con él, todo el scheduler, incluido el bucle de APScheduler. Las llamadas HTTP ya tenían timeout: no eran la causa.
- **Arreglo**:
  - **Logs `json-file`** con rotación (3 × 10 MB) en todos los servicios del compose. Se leen con `docker logs`; el visor de Container Manager ya no los muestra.
  - **Cola de logs no bloqueante** (`core/logging.py`), también para uvicorn: si la salida se bloquea se pierden líneas (antes las INFO/DEBUG), pero no se para nada. Al recuperarse, un `warning` dice cuántas se descartaron. `apscheduler` pasa a `WARNING`.
  - **`command_timeout` de 120 s** en asyncpg, para la API y los jobs.
  - **Vigilante de programaciones atrasadas** (`overdue_watchdog.py`): corre en la API, no en el scheduler. Cada 5 min busca programaciones con más de 15 min de retraso y avisa una vez por cada una al chat privado `TELEGRAM_OPS_CHAT_ID`, nunca al grupo de administración. Sin chat válido, el aviso queda como `warning` en el log de la API.
- **Migración `20261210120000`**: columna `scheduled_deals.overdue_notified_at`, para que los dos workers de uvicorn no avisen dos veces.
- **Desplegado** (squash `2255e70` en `main`, CI completo en verde; comprobado en solo lectura el 2026-12-13):
  - Contenedores recreados el 2026-12-10 a las 19:04 UTC. Los seis (`api`, `scheduler`, `db-backup`, `rembg`, `whatsapp` y `cloudflared`) usan `json-file` con 3 × 10 MB.
  - Copias de la BD de ese día, antes de recrear: `bct-prod-20261210T184507Z.dump` y `bct-prod-20261210T185824Z.dump`.
  - Alembic en `20261210120000` (head), y el md5 de los ficheros revisados (logging, database, main, run_scheduler, vigilante y compose) igual al de `main`.
  - El scheduler publica las programaciones con normalidad y ninguna ha hecho saltar el vigilante. `docker logs buenchollo-scheduler` ya responde: se cierra el pendiente del 2026-12-09.
- **Pendiente**:
  - **`TELEGRAM_OPS_CHAT_ID` no está configurada en producción**: los avisos de retraso quedan solo en el log de la API, que lo advierte al arrancar. Pasos en [`08-deployment.md`](docs/project/08-deployment.md#-variables-clave-del-env-del-nas).
  - Latido del propio scheduler (TD-72) y plazos totales en las llamadas HTTP (TD-73).
- **Docs**: [`08-deployment.md`](docs/project/08-deployment.md), [`04-configuration.md`](docs/project/04-configuration.md) y [`09-troubleshooting.md`](docs/project/09-troubleshooting.md#-el-scheduler-no-publica-las-programaciones).

## 2026-12-09 · Tarjeta de oferta: reintentos sin duplicar posts (PR #173, desplegado)

- **Síntoma**: de vez en cuando un chollo con rebaja salía en el canal con el formato antiguo: foto simple del producto y, en el texto, «💶 Precio: 24,85 € (antes 28,99 €)» y «💰 Ahorro: 4,14 € | -14 %». El 2026-12-09 le pasó a «Rii RT721S Teclado Inalámbrico con Panel Táctil» (20:00, programada); Pedro lo volvió a publicar desde el panel a las 20:13 y salió bien.
- **Causa raíz** (logs de `buenchollo-scheduler`, hora UTC):
  ```
  19:00:10 ERROR   telegram_bot  Telegram sendPhoto (imagen generada) falló: ('Connection aborted.', ConnectionResetError(104, 'Connection reset by peer'))
  19:00:10 WARNING deal_photo    Telegram rechazó la tarjeta (...ConnectionResetError...); se envía la foto original
  ```
  La tarjeta se generó bien; lo que falló fue la red al subirla. `send_deal_post` trataba cualquier fallo que no fuese un tiempo de lectura agotado como un rechazo de Telegram: pasaba a la foto original, que vuelve a poner las líneas de precio. La foto original salió 3 s después (19:00:13), así que un reintento lo habría resuelto. Descartado código viejo: el contenedor ejecutaba lo mismo que `main` (md5 de `deal_photo.py` y `telegram_bot.py`), y las tres rutas que publican chollos (programadas, panel y reactivación) pasan por `send_deal_post`.
- **Frecuencia** (`telegram_publications` desde el 2026-11-24, cuando entró la tarjeta): 5 de 285 publicaciones con «Precio:». 4 tenían rebaja y son este fallo, ~1,5 %, una cada 2-3 días, todas programadas: 2026-12-02 22:00 (cable UGREEN USB C 60W, 6,59 €), 2026-12-05 16:00 (calefactor eléctrico 1500W, 47,02 €), 2026-12-06 15:00 (cámara instantánea HiMont para niños, 34,29 €) y 2026-12-09 20:00 (Rii RT721S, 24,85 €). La quinta (2026-12-03, Nilox, desde el panel) no tenía precio anterior: la foto original era lo esperado. Solo el caso del 9-dic tiene logs; los anteriores se perdieron al recrear los contenedores el 2026-12-07 (también pudo fallar la descarga de la foto).
- **Arreglo** (PR #173, revisado y aprobado por Codex en `272258f`):
  - `telegram_bot.send_photo_bytes` clasifica cada fallo en tres casos:
    - **Reintento** (seguro que no llegó): `ConnectTimeout`, `NewConnectionError`, 429 con `retry_after` de hasta 10 s y, con `RESET_IS_RETRYABLE = True`, `ConnectionResetError`/`BrokenPipeError`.
    - **Entrega dudosa** (se da por enviada, ni reintento ni foto original, para no duplicar el post): `ReadTimeout`, respuesta cortada, `RemoteDisconnected`, 5xx y cualquier error de transporte desconocido.
    - **Rechazo** (foto original): 4xx y 429 largo.
  - `deal_photo` reintenta hasta 2 veces el envío de la tarjeta y la descarga de la foto, con plazos totales reales: 30 s el envío y 15 s la descarga. Cada petición ajusta su timeout al tiempo que quede, con 5 s como mucho para conectar. El worker de programaciones es secuencial y no se atasca.
  - Cada salida con la foto original deja un único `warning` («Post publicado con la foto original en vez de la tarjeta: <motivo>»); los pasos intermedios van como `info`.
- **Decisiones**:
  - Se probó un aviso al canal Admin al salir con la foto original y se **retiró**: se tomó el canal Admin por el canal público (283 de las 287 publicaciones desde el 24-nov salen allí). Corregido el 2026-12-23: es un grupo privado de administración. Queda solo el `warning` del log.
  - `RESET_IS_RETRYABLE` se queda en **True** (decisión de Pedro): el fallo real era un reset, y tratarlo como dudoso habría dejado ese chollo sin publicar. Se cambia en un solo sitio (`telegram_bot.py`).
  - Coste aceptado: un 5xx o un error de transporte desconocido ya no provocan la foto original. Si de verdad no llegó, el chollo no sale en ese momento y hay que publicarlo a mano, en vez de arriesgar un post duplicado. Afecta también al resumen semanal y a la copia de WhatsApp, que usan el mismo envío.
- **Tests**: 131 en la selección ampliada: `test_deal_photo` 53, `test_telegram_bot_safety` 31, `test_weekly_digest` 28 y `test_scheduled_publication_worker` 19. Cubren la clasificación de cada fallo, la no duplicación con el cliente real, el interruptor en sus dos valores, el límite total de los plazos y el warning único. CI completo en verde.
- **Docs**: [`TELEGRAM-TARJETA-OFERTA.md`](docs/guides/TELEGRAM-TARJETA-OFERTA.md) (reglas y diagnóstico), [ADR-021](docs/adr/ADR-021-tarjeta-oferta-telegram.md) (revisión del 2026-12-09), [`09-troubleshooting.md`](docs/project/09-troubleshooting.md) y [`11-current-state.md`](docs/project/11-current-state.md).
- **Desplegado** (PR #173 fusionado en `main` con squash, `358d0ec`, CI en verde):
  - **Share del NAS**: de `4b453b7` a `358d0ec` con `git pull --ff-only` desde el PC. El cambio local de `buenchollo-api/data/categories.json` (hashtags que escribe la API en producción) se conserva intacto.
  - **Reinicio**: `docker restart buenchollo-api buenchollo-scheduler` el 2026-12-09 a las 22:23 UTC. Sin rebuild: no hay dependencias ni migraciones nuevas.
  - **Verificado**:
    - `buenchollo-api` healthy; `/health` 200 con `environment: production` y `/health/ready` 200.
    - Alembic en `20261207120000` (head).
    - Logs de la API sin errores.
    - md5 de `deal_photo.py` y `telegram_bot.py` dentro del contenedor iguales a `358d0ec`, y los dos contenedores cargan el código nuevo (`CARD_SEND_BUDGET_SECONDS` 30, `RESET_IS_RETRYABLE` True).
    - `buenchollo-scheduler` (sin healthcheck): running, sin reinicios ni OOM, con `python -m app.run_scheduler` activo desde las 22:23:13 UTC y consumiendo CPU.
  - **Pendiente** (cerrado el 2026-12-10 con el cambio a `json-file`, #175): revisar los logs de arranque del scheduler. `docker logs buenchollo-scheduler` se cuelga, incluso con `--tail`, porque siguen bloqueadas varias lecturas de `docker logs` de la investigación de esa tarde (corren como root). Hay que pararlas con `ssh -t nas-zambu "sudo pkill -f 'docker logs'"` y volver a mirar los logs.

## 2026-12-07 · Portadas del blog siempre fotográficas (item 33, desplegado)

- **Datos en producción**: 10 de los 15 artículos programados del 7 al 21-dic llevaban de portada una ilustración (SVG de las carpetas «Claude - …» o renders planos). Se generaron portadas nuevas con `gpt-image-2.5-flare` en el estilo del blog (foto realista, fondo oscuro, luz azul/cian) y se cambió solo `cover_image_url` (y el alt de 6 que describían la ilustración); fechas y texto intactos. Las imágenes antiguas siguen en Storage.
- **API** (`blog_autopublish`): nunca usa SVG ni ilustraciones de portada. Sin foto en la carpeta, genera una con IA (~0,02-0,03 USD) y su alt; si falla, el artículo se queda en borrador con aviso. Quita `resvg-py`. Detalle en [`BLOG-AUTOPUBLICADOR.md`](docs/guides/BLOG-AUTOPUBLICADOR.md).
- **Desplegado** (#168 aprobado por Codex en `434f844` → `develop` `8125f8e`, #169 → `main` `7fb89b0`, CI completo en verde): share del NAS en `main` por fast-forward y `docker restart buenchollo-api buenchollo-scheduler` (sin migraciones, Alembic en `20261207120000`; quitar `resvg-py` no exige rebuild). Verificado: `/health` y `/health/ready` 200, scheduler con sus jobs (incluido `run_blog_autopublisher`) y sin errores, el contenedor ve las 2 referencias de estilo y el modelo `gpt-image-2.5-flare`, y los 15 artículos del 7 al 21-dic siguen `scheduled` a las 21:00 con las portadas nuevas.

## 2026-12-07 · Publicador del blog: listas, tablas, resumen rápido y veredicto (desplegado)

- **API** (`blog_autopublish`, PR #164, aprobado por Codex en `167fa81`): el importador convierte las listas (anidadas por sangrado) y las tablas del Markdown en `bulletList`/`table`; las filas irregulares se rellenan hasta la más ancha sin perder celdas. «Ventajas» y «A tener en cuenta» salen como listas. Tras la intro añade la tabla «Resumen rápido: nuestra selección» (si hay 2 o más productos con ficha) y los párrafos de la conclusión van en el callout `verdict` (solo párrafos, como exige el editor). El título SEO se guarda sin «| BuenChollo» al final. Las tablas que nombran un producto quitado o sustituido se quitan, y los ítems de listas entran en la reescritura de menciones. Solo afecta a lo que se importe a partir de ahora; sin migraciones ni dependencias.
- **Desplegado** (#164 → `develop` `bb555f4`, #165 → `main` `e7cb97e`, CI completo en verde): share del NAS en `main` por fast-forward y `docker restart buenchollo-api buenchollo-scheduler` (Alembic sigue en `20261207120000`, sin backup al no haber migración). Verificado: `/health` y `/health/ready` 200, scheduler con sus jobs (incluido `run_blog_autopublisher`) y sin errores, y los 15 artículos del 7 al 21-dic siguen `scheduled` a las 21:00.

## 2026-12-07 · Artículos del blog: lectura y guardas SEO (desplegado)

- **Web** (PR #160, de Codex, revisado por Claude): `ContentRenderer` da estilo a listas, envuelve las tablas en un contenedor con desplazamiento horizontal propio (la página no se desborda a 375 px) y añade los recuadros «Resumen rápido» (callout `summary`) y de veredicto. `canonical`/`og:url` del blog solo aceptan una URL absoluta o una ruta que empiece por `/` (también `HTTPS://`); cualquier otro valor cae en la URL propia del post.
- **API**: `BlogPostCreate`/`BlogPostUpdate` normalizan `canonical_url` al guardar (vacío o slug suelto → `null`) y el dominio acepta el callout `summary`. Sin migraciones ni dependencias.
- **Desplegado** (#160 → `develop` `1d31d16`, #161 → `main` `61fda7e`, CI completo en verde y Workers Builds publicado): share del NAS en `main` por fast-forward y `docker restart buenchollo-api buenchollo-scheduler` (Alembic sigue en `20261207120000`). Verificado: `/health` y `/health/ready` 200, scheduler con sus jobs y sin errores; con Playwright a 1366 y 375 px en «Mejores mandos para PC» (tabla) y «Robots aspiradores con friegasuelos» (listas): `scrollWidth` igual al viewport, la tabla se desplaza dentro de su caja (483 px en 341) y canonical y `og:url` absolutos con la URL del post. El de destructoras se publica hoy a las 21:00 y no se pudo ver en público.
- **Cola del blog 15-21 dic** (CLI `import --drive-folder-id … --schedule …`, las 7 carpetas más antiguas de «Sin publicar», una por día a las 21:00, todas completas y programadas; quedan en `blog_drive_imports`): teclados mecánicos inalámbricos (15), micrófonos USB (16), proyectores portátiles (17), tablets de gama media (18), NAS domésticos (19), ratones ergonómicos (20) y cámaras de acción (21). Categorías que eligió la IA y conviene revisar: NAS → «Hogar y Electrodomésticos», cámaras de acción → «Accesorios». Sustituidos por no estar en Amazon.es: Keychron K8 Pro → The G-Lab Keyz Elite, Wimius P64 → Thunrlge Mini Proyector 4K, GoPro Hero 13 Black → DJI Osmo Action 5 Pro, Akaso V50X → Apexcam M90.

## 2026-12-07 · Publicador automático del blog desde Drive (desplegado)

- **Módulo `blog_autopublish`** ([ADR-027](docs/adr/ADR-027-publicador-automatico-blog.md) propuesta, guía [`BLOG-AUTOPUBLICADOR.md`](docs/guides/BLOG-AUTOPUBLICADOR.md)): lee el Markdown de cada carpeta de «Sin publicar», busca los productos en Amazon, les quita el fondo (rembg), elige portada y categoría con `gpt-5-nano`, monta el post con la plantilla del artículo de VR y lo programa a las 21:00 según el calendario (diario con 7 o más pendientes; si no, prioridad al fin de semana). Producto que no está en Amazon.es: sustituto reescrito con los datos de su ficha; si no hay, se quita; con menos de 2, borrador y aviso al Admin. Mueve a «Publicados» lo ya publicado.
- **Cola programada a mano** (CLI, programación nativa, una al día a las 21:00): destructoras (7-dic), smartwatches (8), WiFi Mesh 7 (9), power banks (10), auriculares ANC (11), SSD externos (12), webcams 4K (13) y básculas (14). Cada texto escrito por la IA se revisó frase a frase contra la ficha de Amazon y se quitaron los datos sin respaldo. Las carpetas están en «Publicados».
- **Comprobación de datos sin revisión humana**: cada afirmación de un sustituto pasa dos veredictos de `gpt-5-nano` contra la ficha y un filtro determinista (`domain/grounding.py`: cifras que no constan y frases sobre «la ficha»).
- **Concurrencia** (revisión de Codex): reserva `in_progress` en `blog_drive_imports` antes de crear nada, más un índice único parcial por hueco de publicación. Mover a «Publicados» también se reserva (`moving`): solo una pasada mueve la carpeta. El job no programa en un día que ya tiene un artículo, aunque se haya puesto a mano.
- **Drive**: `authorize-drive --client-file … --write-env …` guarda las credenciales en el `.env` del NAS sin mostrarlas (guía [`BLOG-DRIVE-OAUTH.md`](docs/guides/BLOG-DRIVE-OAUTH.md)).
- **Desplegado** (aprobado por Codex en 991898c; #155 → `develop`, #157 → `main`, CI verde): `pg_dump` previo `bct-prod-20261207T005504Z.dump` (11,3 MB, 76 tablas con datos), share en `main`, rebuild de `buenchollo-api`/`buenchollo-scheduler` (`resvg-py`), Alembic `20261207120000` (head), `buenchollo-rembg` arriba y `BLOG_AUTOPUBLISH_*`, `REMBG_URL` y `BLOG_DRIVE_*_FOLDER_ID` en el `.env` del NAS. Comprobado: `/health` y `/health/ready` 200, el job está registrado en el scheduler, lee Drive con el token del dueño (59 carpetas pendientes), los días 7-14 constan ocupados y el 15-dic programaría a las 21:00; `run-job` devuelve `moved=0 (hoy ya hay artículo)` y los 8 posts siguen programados.
- **`rembg` 2.0.89 roto**: devuelve 500 en cada petición (FastAPI 0.165.1 + OpenTelemetry 1.46.0). Se fija la 2.0.88 (#158), probada en el NAS (≈25 s por foto).
- **SEO**: 15 de los 16 posts publicados tenían `canonical_url` con un slug corto sin `/`, que apuntaba a `https://buenchollotech.com/<slug>` (404). Se vaciaron en la BD (copia de los valores previos guardada aparte) y cada post usa su propia URL.
- Las fotos de producto del publicador salen todas en un lienzo de 600 × 600 (el ajuste del `ContentRenderer` para móvil fue aparte, PR #153).

## 2026-12-07 · Imágenes del blog sin desbordar en móvil (desplegado)

- **Web** (PR #153, revisado por Codex): en el cuerpo de los artículos (`ContentRenderer`), las imágenes de ancho normal pasan de `max-w-md` (28rem fijos) a `max-w-[min(28rem,100%)]`, así nunca superan la columna y no hay desplazamiento horizontal a 375 px; las de ancho completo siguen en `w-full`. Test en `ContentRenderer.test.tsx`. Solo web: sin cambios en la API ni migraciones.
- **Despliegue** (PR #153 a `develop`, release #154 a `main` `2756b73`, CI completo en verde; Workers Builds publicó la web): sin tocar el NAS. Verificado en producción con Playwright a 375 px en «Mejores gafas de realidad virtual de 2026 para jugar»: `scrollWidth` 375, las 4 imágenes de ancho normal a 343 px y ninguna imagen fuera del viewport.

## 2026-12-06 · El menú lateral sigue el orden de /categorias (TD-71 cerrada, desplegado)

- **Web**: el menú lateral (`CategoriesDrawer`) deja `GET /v1/categories?has_deals=true` y se alimenta, al abrirse, de `GET /v1/categories/overview` (la misma URL que `/categorias`, caché `s-maxage=30`) ordenado con `buildCategoryTree`: mismas categorías principales con chollos activos (el recuento del padre incluye sus subcategorías), mismo orden y mismo desempate. Sin subcategorías en el menú, como antes. Test `CategoriesDrawer.test.tsx`.
- **API**: el overview añade `icon` (campo nuevo y opcional, el que pinta el menú). Hay que reiniciar `buenchollo-api` en el NAS antes de publicar la web; si la web sale antes, el menú solo pierde los iconos (usa el genérico). `GET /v1/categories?has_deals=true` se conserva en la API, ya sin uso en la web.
- **Despliegue** (PR #149 a `develop`, release #150 a `main`, CI completo en verde): share del NAS en `main` (`c4cb145`), `docker restart buenchollo-api buenchollo-scheduler` (sin dependencias ni migraciones; Alembic `20261206120000`). Verificado en producción: `/health` 200, el overview devuelve `icon` y el menú lateral sale en el mismo orden que `/categorias` con sus iconos.

## 2026-12-06 · Categorías ordenadas por chollos activos

- **Web** (PR #147, release #148, revisado por Codex): en `/categorias` los pasillos (barra de saltos y bloques) y sus subcategorías se ordenan por chollos activos de más a menos (el recuento del padre ya incluye sus subcategorías); a igualdad, alfabético en español, y las vacías al final. Lo hace `buildCategoryTree` (`features/categories/tree.ts`), así que la categoría y la subcategoría siguen el mismo orden; `display_order` deja de decidirlo ([ADR-026](docs/adr/ADR-026-categorias-pasillos.md)). Tests con la forma real del overview y de desempate. Solo web: sin cambios en la API ni migraciones; lo publica Workers Builds al fusionar en `main`.
- **Pendiente** (TD-71, cerrada en la entrada de arriba): el menú lateral (`CategoriesDrawer`) seguía por `display_order`.

## 2026-12-06 · Categorías en «pasillos» y fin de los tops (desplegado)

- **Desplegado** (PR #144 → `develop` `ca43d5b`; PR #145 → `main` `ae1765b`, CI en verde; cierre de la documentación en la #146): backups previos en el home del usuario SSH del NAS, fuera del share y con permisos 600: `~/backups/buenchollo/bct-prod-pre-pasillos-20261206T134125Z.dump` (`pg_dump -Fc`, 12,5 MB, 77 tablas con datos, validado con `pg_restore -l`) y `~/backups/buenchollo/bct-prod-product_top_votes-20261206T134125Z.sql` (`--data-only` de los votos). Share en `main` por fast-forward y `docker restart buenchollo-api buenchollo-scheduler` (sin dependencias nuevas); Alembic aplicó `20261206120000`. «Actualizar portadas» lanzado dentro del contenedor. Verificado: `/health` y `/health/ready` en 200, las 91 categorías con portada, tops y votos en 404, `CollectionPage` + `ItemList` + `BreadcrumbList` en el head SSR, sitemap con las 54 categorías con chollos, vistas sin desbordamiento a 390 y 1280 px y logs sin errores.

- **Diseño** ([ADR-026](docs/adr/ADR-026-categorias-pasillos.md)): Pedro eligió la propuesta C · «Pasillos». `/categorias`, la categoría y la subcategoría muestran foto, número de chollos activos, mayor descuento (pegatina «hasta −X %»), abanico con los 3 mejores chollos y la estantería de subcategorías con foto. Mobile-first, claro y oscuro, sin desbordamiento a 390 px. El menú «Tops y categorías» pasa a «Categorías».
- **Tops retirados** (ADR-018 sustituido): tabla `product_top_votes`, endpoints `/v1/catalog/tops|my-votes|products/{id}/vote`, servicios, tests, UI y CSS del podio. No había URLs públicas de tops (vivían dentro de `/categoria/{slug}`), así que no hacen falta 301.
- **API**: `GET /v1/categories/overview` (público, caché 30 s) con todo lo que pintan las vistas; `PATCH /v1/categories/admin/{id}` (intro y portada manual o «automática») y `POST /v1/categories/admin/covers/refresh`. Job horario `refresh_category_covers` (minuto 23): portada del mejor chollo activo, se conserva sin chollos y, si nunca tuvo, imagen de Amazon (`searchItems`) en WebP en `deal-images/categories/`. La portada manual gana siempre: el refresco la salta y guarda con un `UPDATE` condicionado (`set_auto_cover`), y el resumen la marca `cover_is_manual`. Pendiente: TD-70 (1 TPS de Amazon por proceso).
- **Migración `20261206120000`**: borra `product_top_votes`, añade `categories.cover_image_url/cover_source/cover_updated_at`, rellena portadas desde el historial y una intro propia en las 91 categorías (solo donde estaba vacía). **Backup de los votos antes de desplegar.** En local: 80 portadas desde chollos y 11 desde Amazon, 91/91.
- **SEO**: H1 «Chollos de X», title con el número de ofertas, meta ≤ 158, canonical, migas visibles + `BreadcrumbList` y `CollectionPage` con `ItemList`, todo en el head SSR. Las categorías sin chollos activos son `noindex` y salen del sitemap.
- **Rendimiento**: 1 llamada en `/categorias` (antes 2) y 2 en la categoría (antes 4); fotos con tamaño fijo, `fetchpriority` en la primera y `lazy` en el resto, `srcset` en las de Amazon. Fuentes precargadas y con respaldo métrico (`size-adjust`), que quita el salto al cargar la fuente en toda la web. Lighthouse móvil igual o mejor que `develop`; abiertas TD-68 (cookies de terceros de las imágenes de Coolmod) y TD-69.

## 2026-12-05 · Canal de WhatsApp: tope de 48, lo más reciente primero y fuera lo que ya no está en oferta

- **Incidente (2026-12-04)**: desde las 10:02 los chollos salían en Telegram, Instagram y Facebook pero no en WhatsApp. La pasarela estaba conectada y como propietaria del Canal; el job llegaba al tope diario (`WHATSAPP_DAILY_LIMIT=15`) y salía sin log ni aviso. Con ~20-25 chollos al día, lo sobrante se publicaba de madrugada (la cola iba de la más antigua a la más reciente) y se comía el cupo del día siguiente: el 4-dic, 10 de las 15 fueron chollos de la noche anterior. Desde el 27-nov se publicaban siempre 15 al día, y el 29 y el 30-nov se descartaron 22 por la caducidad de 12 h.
- **Producción (2026-12-05)**: `WHATSAPP_DAILY_LIMIT=48` en el `.env` del NAS (copia previa `.env.bak-20261205-whatsapp-limit`; `WHATSAPP_MIN_INTERVAL_MINUTES` sigue en 20, así que el ritmo real lo marca el intervalo y no el tope) y `up -d --force-recreate buenchollo-api buenchollo-scheduler`. Ese mismo día salió la publicación 16 del día, que con el tope antiguo se habría quedado en cola.
- **Código** (PR #140, revisado por Codex): con cola acumulada sale primero **el más reciente** (`next_due` ordena por `created_at` descendente). Se quita el corte fijo de 12 h: solo se descarta lo de un chollo **«Sin oferta»** (`status = expired`) o con `expires_at` pasado, en una sola sentencia `UPDATE … WHERE pendiente AND chollo caducado RETURNING`. Con dos ejecuciones a la vez, la segunda espera al bloqueo y ya no la devuelve. Se guarda antes de avisar, con un solo aviso al Admin. Lo que no es de un chollo (resumen semanal) no se descarta. Tests unitarios y de integración, incluida la concurrencia real con dos conexiones; `scripts/create_test_schema.py` crea ahora también `whatsapp_posts`. Sin migración.
- **Desplegado** (PRs #140 y #141, merge `47e1b02`): CI de `develop` y de `main` en verde, incluida la integración con Postgres. Share en `main` y `docker restart buenchollo-api buenchollo-scheduler`, sin migraciones ni dependencias nuevas; el `.env` mantiene el tope de 48. `/health` y `/health/ready` en 200 y el scheduler sin errores. WhatsApp siguió publicando: Cecotec Lavadora 10 kg, encolada a las 10:00 y publicada a las 10:03, la 18.ª del día. La copia del `.env` anterior se movió fuera del repo, al home del usuario del NAS con permisos 600. El orden de salida lo cubren los tests; sin cola acumulada no se pudo observar en vivo.
- **Pendiente de vigilar**: la pasarela se reconecta cada ~50 min desde el 1-dic por un `stream:error` al acusar Estados de contactos (`<ack class="status">`, fallo conocido de Baileys); no ha impedido publicar.

## 2026-12-04 · Recorte con marco y aviso de duplicado al autorrellenar

- **Recorte de la imagen** (panel de publicación): el marco empieza en la imagen entera y se encoge arrastrando sus 4 lados y 4 esquinas, o se mueve arrastrando desde dentro (proporción libre, ratón y táctil con pointer events, sin librería nueva). Geometría pura en `features/telegram/crop-frame.ts`; el cortador entrega el mismo `CropArea` a la plantilla común, así que tarjeta y post no cambian.
- **Autorrelleno con un ASIN que ya tiene chollo** (`POST /v1/products/preview-from-url`): si está **programado**, el aviso da fecha y hora y abre esa programación (nunca se programa otra: `DealAlreadyScheduled`); si está **publicado**, dice «publicado hace N días» y ofrece «Programar de nuevo» (solo al pulsarlo se repite la búsqueda con `reuse_existing` y se traen los datos nuevos; el chollo sigue en la web con los datos nuevos y la programación solo lo relanza a las redes, renovando su fecha al publicarse; cancelarla no lo despublica); **borrador** o **«Sin oferta»** no avisan y se reaprovechan. La programación recibe `deal_id` y actualiza ese registro (y reutiliza su fila de `scheduled_deals`) en vez de crear otro; al reaprovecharlo, `created_by` pasa al admin que lo reprograma. Las programaciones van siempre a todas las plataformas (web y redes). Sin migración.
- **Concurrencia** (revisión de Codex, PR #136): reaprovechar un chollo bloquea su fila (`SELECT ... FOR UPDATE`) antes de mirar su programación, así que dos «Programar» simultáneos no crean dos ni se sobrescriben: el segundo recibe `DealAlreadyScheduled`. Un choque con la única `scheduled_deals_deal_id_key` también se traduce a ese 409. Test de integración con dos conexiones reales (`test_schedule_concurrency_integration.py`).
- **Desplegado** (PRs #136 y #137, merge `3bacadd`): CI de `develop` y de `main` en verde; Worker redesplegado por Workers Builds; share en `main` y `docker restart buenchollo-api buenchollo-scheduler` (sin migraciones ni dependencias nuevas, Alembic sigue en `20261203120000`). `/health` y `/health/ready` en 200. Verificado en producción con datos reales, sin crear ni cambiar nada: un ASIN programado muestra fecha y hora y «Ver programación» abre la suya; un ASIN publicado muestra «publicado hoy» y «Programar de nuevo» abre el panel con los datos nuevos (cerrado sin programar); el recorte empieza en la imagen entera, se encoge desde esquina y lado y se mueve desde dentro (cancelado sin subir nada).

## 2026-12-03 · «Sin oferta» encontrable y borradores aparcados revisados a diario

- **Búsqueda**: `/explorar?q=` encuentra también las fichas «Sin oferta» (`include_expired`), en una sección aparte «Sin oferta ahora» detrás de las ofertas; la tarjeta dice «SIN OFERTA · precio actual», sin precio tachado ni descuento, y el botón «Ver en la tienda». Antes el HUAWEI FreeClip 2 (sin oferta) no aparecía al buscarlo.
- **Ficha sin oferta**: la tarjeta principal muestra «Precio actual · sin oferta», el precio y «Comprobado hace N h en Amazon» (Amazon solo con ≤ 24 h).
- **Admin**: la columna «Estado» ya no se parte en varias líneas (insignia y detalle en una línea; fecha compacta).
- **Borradores aparcados** ([ADR-017](docs/adr/ADR-017-catalogo-permanente.md) § 8): `deals.parked_reason` (migración `20261203120000`, backfill de 60 borradores y del ASUS TUF 750W que seguía en `scheduled`). `price_check` los publica como «Sin oferta» o «Activo» y avisa al canal Admin de los que vuelven a estar en oferta; nunca al canal oficial.
- **Desplegado** (PRs #132 y #133, merge `736e52c`; `main` quedó ese día en `428f1b9`, con la #135): backup previo `bct-prod-20261203T074426Z.dump`, Alembic `20261203120000` aplicado al reiniciar API y scheduler, `/health` y `/health/ready` en 200. Verificado en producción: la búsqueda «HUAWEI FreeClip 2 Auriculares Bluetooth» encuentra la ficha sin oferta, la ficha muestra «Precio actual · sin oferta 177,50 €», la tabla del admin queda compacta y hay 61 borradores aparcados. Vista previa de `price_check` (sin aplicar): la ejecución de la madrugada publicará 43 como «Sin oferta» y 1 como «Activo» (JBL Xtreme 5) con aviso al canal Admin.

## 2026-12-02 · Hero visual en la portada y `ws` actualizado

- **Hero de portada** (PR #127/#128 y #130/#131): `features/home/HomeHero.tsx` sustituye al banner rotatorio de tops (`TopBanner`, `bannerTops` y sus tests, borrados; la portada deja de pedir los tops que solo alimentaban el banner). Imagen original `public/images/home-hero-neon.jpg` (544 KB, alineada con la portada de Facebook) con titular, texto y CTA en HTML accesible: «La tecnología que quieres. Al precio más bajo.» y «Ver los chollos» a `/explorar`. #130 lo compacta (461 → 392 px en escritorio, 512 → 440 px en móvil). Durante una campaña sigue saliendo `CampaignHero`. QA a 1440 × 900 y 390 × 844 sin desbordamiento. Solo web: desplegado por Workers Builds al fusionar en `main`.
- **Dependencias** (PR #129): override `ws` 8.23.1 en `buenchollo-web/package.json` y `audit-allowlist.json` sin excepciones. **TD-50 cerrado**: el aviso de `picomatch` (GHSA-fc5q-39xc-vjpf) ya no sale en `npm audit --omit=dev` (comprobado el 2026-12-03: 0 vulnerabilidades).

## 2026-11-30 · Admin de chollos con buscador; programaciones canceladas a borrador

- **`/admin/chollos`** (PR #126): buscador por nombre o marca, pestañas por estado con recuento (`GET /v1/deals/admin/counts`) y «Cargar más» de 100 en 100; antes solo traía los 200 más recientes.
- **Publicador automático**: una programación cancelada (precio +10 % o sin stock) devuelve el chollo a borrador; antes quedaba en `scheduled` para siempre (59 en producción, corregidos). El 2026-12-03 se añadió `parked_reason` para que la revisión diaria los recupere.
- **Hero de campaña**: al llegar la cuenta atrás a 0 recarga la portada.

## 2026-11-26 · Facebook automático e iconos de redes en la web

- **Facebook activo** (PR #122, [ADR-025](docs/adr/ADR-025-publicacion-pagina-facebook.md), guía [`FACEBOOK.md`](docs/guides/FACEBOOK.md)): módulo `facebook` con el mismo patrón que Instagram (suscriptor de `DealPostPublished` → cola `facebook_posts` → job `publish_facebook_queue` cada 2 min). Sube la tarjeta en multipart a `/{page_id}/photos` con el token de página que da el usuario del sistema `bct-publicador`. Texto con emojis estándar, enlace de compra, aviso de afiliado (`FACEBOOK_DISCLOSURE`) y `/facebook` (fuente «Facebook» en la analítica; migración `20261127120000`).
- **Puesta en marcha**: página en el porfolio, asignada a `bct-publicador`, caso de uso de páginas en la app y token nuevo (5 permisos). Backup previo `bct-prod-20261126T211138Z.dump`; API y scheduler recreados con `up --force-recreate` (`docker restart` no recarga el `.env`). Primer post publicado: HyperX Cloud III S.
- **Web** (PR #124, release #125): iconos de Facebook, Instagram, Telegram y WhatsApp (solo icono) en la barra de navegación, en lugar de los botones de Telegram y WhatsApp, y en el pie.

## 2026-11-26 · Canal de WhatsApp: activo, sin copia al Admin y revisión de código

- **Activo en producción** (PRs #118-#120): backup previo `bct-prod-20261126T195210Z.dump`, Alembic `20261126120000`, contenedor `buenchollo-whatsapp` levantado y vinculado a la cuenta propietaria del Canal «Buenchollo Tech» (`WHATSAPP_CHANNEL=120363409389054215@newsletter`). Primera publicación: GL.iNet Flint 2, con su tarjeta.
- **#119**: por enlace de invitación WhatsApp no da el rol de la cuenta; la pasarela lo pide por JID.
- **#120**: sin copia «versión WhatsApp» al canal Admin cuando la publicación va sola al Canal; el resumen del domingo también va al Canal (`WhatsAppPostRequested`).
- **Revisión de código** (ver ADR-024 § Revisión): duplicados comprobados dentro del savepoint; copia al Admin solo si el canal no va a WhatsApp (`app/core/channels.py`); el panel dice «Saldrá en el Canal de WhatsApp» (`whatsapp_queued`) en vez de un falso error; resumen semanal sin repetir y respetando `WHATSAPP_CHANNELS`; la pasarela espera el acuse de WhatsApp (502 rechazo, 504 sin acuse) y limita la subida a 75 s; la pasarela solo recibe su token (no el `.env`); rol del Canal comprobado cada 6 h; token o Canal mal configurados avisan una vez sin gastar intentos; `whatsapp` ya no importa el formato de Telegram.

## 2026-11-26 · Canal de WhatsApp automático

- **En `develop`**: publicación automática en el Canal de WhatsApp ([ADR-024](docs/adr/ADR-024-publicacion-canal-whatsapp.md), guía [`WHATSAPP.md`](docs/guides/WHATSAPP.md)). Copiar a mano imagen y texto desde el canal Admin era lento; WhatsApp no tiene API oficial para Canales.
- **Pasarela** `whatsapp-gateway/` (contenedor `buenchollo-whatsapp`, Node 22 + Baileys 7.0.0-rc14 fijada): se vincula a la cuenta del Canal como dispositivo, sin navegador ni puerto publicado; `/status`, `/channel` y `/send` con token. Sube las imágenes por la ruta propia de Canales (Baileys aún no lo hace bien, issue #2199).
- **Módulo `whatsapp`** en la API: suscriptor de `DealPostPublished` → cola `whatsapp_posts` (migración `20261126120000`) → job `publish_whatsapp_queue` cada minuto con ritmo de persona (≥ 20 min entre publicaciones, ≤ 15 al día, margen aleatorio). Avisos al canal Admin si se desvincula, si falla o si no confirma. El panel pasa a la cola la versión WhatsApp editada a mano.
- **Para activarlo**: variables `WHATSAPP_*` en el `.env` del NAS, levantar la pasarela, recrear API y scheduler y escanear el QR (`whatsapp-gateway/data/qr.png`). Pasos en la guía.

## 2026-11-24 · «Top de la semana» solo con chollos nuevos

- **En `main`** (PR #117, merge `e1e9ae6`). `published_at` se renueva al reactivar un chollo antiguo (revisión nocturna, alta del mismo producto, programada), así que el lateral «Top de la semana» y el resumen de los domingos colaban chollos de hace meses. Nueva columna `deals.first_published_at` (migración `20261124150000`): la rellena un trigger al pasar a `active` y el histórico toma la fecha más antigua conocida. `get_top_discount_active_since` filtra por ella.

## 2026-11-24 · Instagram activo, bus de eventos y revisión

- **Instagram en marcha** (guía [`INSTAGRAM.md`](docs/guides/INSTAGRAM.md), sección «Puesta en marcha»): app de Meta «BuenCholloTech Publicador», porfolio empresarial «Buenchollotech», @buenchollotech evaluadora y en el porfolio, y usuario del sistema `bct-publicador` cuyo token (sin caducidad) está en el `.env` del NAS. Primer post: OBSBOT Tiny 3.
- **Token de usuario del sistema** (PR #114): Meta ya no da el inicio de sesión de Instagram a apps nuevas; con tokens `EAA…` el cliente usa `graph.facebook.com`, sin renovación, y `INSTAGRAM_USER_ID` fija la cuenta.
- **`INSTAGRAM_CHANNELS`** (PR #115): las programadas salen en el canal Admin, no en el principal; en producción cuentan los dos (`main,admin`).
- **Revisión de código** ([ADR-023](docs/adr/ADR-023-bus-de-eventos-entre-modulos.md)): bus de eventos en `app/core/events.py` y raíz de composición en `app/core/bootstrap.py`. Telegram (panel y worker) emite `DealPostPublished` y no conoce a Instagram; Instagram avisa con `AdminAlert` y no importa nada de Telegram. Un post fallido ya no guarda su JPEG. `/notify` deja de devolver `instagram_queued`. Deuda nueva: TD-65 a TD-67.

## 2026-11-24 · Instagram automático y collage semanal en 3:2

- **En `main`** (PR #113, merge `dcb2919`). Migraciones `20261124120000` y `20261124130000`.
- **Instagram** ([ADR-022](docs/adr/ADR-022-publicacion-instagram.md), guía [`INSTAGRAM.md`](docs/guides/INSTAGRAM.md)): los chollos del canal principal de Telegram se publican también en el feed (misma tarjeta, texto sin enlaces con «enlace en la bio» y hashtags). Cola en BD (`instagram_posts`) y job del scheduler cada 2 min; la imagen la sirve la propia API mientras está pendiente; reintentos, aviso al canal Admin y renovación semanal del token. Apagado hasta configurar el token (`INSTAGRAM_ENABLED`). Migraciones `20261124120000` y `20261124130000`.
- **Medición**: `/instagram` redirige a la portada con `utm_source=instagram` (enlace de la bio) y la analítica tiene la fuente «Instagram».
- **Collage del resumen semanal**: 1200 × 800, el mismo formato que la tarjeta de cada chollo, para que todo el canal tenga el mismo ancho (5 columnas × 2 filas de tarjetas verticales).

## 2026-11-23 · Posts sin líneas de precio (van en la tarjeta)

- **En `main`** (PR #112, merge `63bbfae`). Sin migraciones.
- El texto de los posts deja de repetir «💶 Precio …» y «💰 Ahorro …», que ya muestra la tarjeta de oferta: la plantilla no las escribe si habrá tarjeta, y al enviar se quitan con tarjeta o se añaden si al final sale la foto original (ningún post sin precio). Republicar un texto sin precio solo corrige la fecha de fin. Limpieza de los textos de los chollos programados pendientes en la BD.
- Ajustes de la tarjeta: logo de la tienda más grande (hasta 260 × 56) y precio anterior legible (números más oscuros y raya roja fina semitransparente).

## 2026-11-23 · Tarjeta de oferta «Simple claro» en todas las publicaciones

- **Desplegado** (PR #111, merge `dac0931`): web y API; API y scheduler reiniciados en el NAS. Sin migraciones (Alembic `20261122120000`).
- **Imagen de cada chollo en Telegram** ([ADR-021](docs/adr/ADR-021-tarjeta-oferta-telegram.md), guía [`TELEGRAM-TARJETA-OFERTA.md`](docs/guides/TELEGRAM-TARJETA-OFERTA.md)): tarjeta 1200 × 800 generada con Pillow según el diseño de `_handoff/plantilla-telegram-oferta/` (foto, insignia de descuento, logo de la tienda, precio, anterior tachado, «Ahorras X €» y logo del canal). Cuadra con las referencias (~1 % de píxeles distintos). Ajustes pedidos: logo del canal a 340 px, ahorro más grande y logo de tienda en la pastilla (Amazon y Coolmod en `app/assets/images/stores/`).
- **Un punto único** (`deal_photo.py`) para todos los envíos: panel, programadas, republicación al canal Admin y copia de WhatsApp. El panel envía precio, descuento y tienda; si no, los del chollo guardado.
- **Nunca bloquea**: sin precio anterior, foto ilegible, fallo de composición o rechazo de Telegram → foto original. `DEAL_CARD_ENABLED=false` la apaga.
- **Revisión independiente** y correcciones: una conexión caída ya no da un post por publicado; un «antes» vacío en el panel no se completa con el del chollo; la insignia lleva el mismo % que el texto; la copia de WhatsApp no se duplica; cookies solo en el mismo host; claves de tienda sin acentos.
- **Descargador de imágenes**: conserva cookies entre redirecciones del mismo host (las fotos de Coolmod no bajaban).
- ⚠️ **Tiendas nuevas**: logo, color e icono del enlace antes del primer chollo (lista en la guía y en el runbook de afiliación).

## 2026-11-23 · Collage del resumen semanal más ancho

- **Desplegado** (PR #110, merge `ce22e74`).
- El resumen del domingo 22 salió en el chat del móvil con la imagen recortada arriba (cabecera) y abajo (fila 9-10): Telegram recorta la vertical 5:6 (1080×1296) cuando la publicación lleva pie de foto. Pasa a 1280×1152 (10:9, algo más ancha que alta), con el mismo diseño (`weekly_collage.py`).

## 2026-11-22 · Revisión independiente de los cambios del día y dos arreglos

- **Aviso del post**: lo decide el servidor. `/telegram/generate` recibe `affiliate_program_id` y lee el aviso de la BD; el `notice` que mande el navegador se ignora. Un post de Coolmod salió con el aviso ya retirado porque el panel llevaba abierto desde antes del cambio.
- **IA del autocompletado de redes**: si cae, ya no se aplican sus textos de rescate (título recortado y «Varios»). La API responde `copy_ok: false`; el panel solo resume la descripción del catálogo y no pone categoría. Si la llamada caduca (ahora 60 s) o falla, también resume. La respuesta se descarta si el formulario ya es otro chollo.
- **Revisión independiente** (PR #104 a #107) y correcciones:
  - `downgrade` de la migración del aviso sin vuelta atrás: rellenaba programas que nunca lo tuvieron.
  - Rollback si falla la lectura de la tienda en `/notify`, para que el registro de la publicación no se pierda.
  - Datos de la tienda delimitados en el prompt (inyección de instrucciones).
  - El resumen nunca pasa de 500 caracteres.
  - Una frase de esta bitácora que no cuadraba con el código.

## 2026-11-22 · Iconos premium de tiendas y WhatsApp registrados

- **En uso en el enlace de compra (🛒)**: Xiaomi, AliExpress y Steam, además de Amazon y el genérico.
- **Guardados para más adelante** (TD-64): Samsung, cuyo logo son dos emojis y el 🛒 es uno solo, y WhatsApp, para enlazar el Canal desde los posts.
- Registro completo de `custom_emoji_id` en [`docs/guides/TELEGRAM-EMOJIS.md`](docs/guides/TELEGRAM-EMOJIS.md).

## 2026-11-22 · Icono del enlace de compra según la tienda

- El 🛒 de los posts de Telegram era siempre el emoji premium de Amazon, también en Coolmod. Ahora `link_icon_for` (`post_generator.py`) elige por la tienda del chollo (publicación desde el panel con `deal_id`; el enlace de Awin no dice la tienda) o, si no se conoce, por el dominio del enlace de cada línea: Amazon conserva su logo y el resto usa el genérico (`5271604874419647061`) hasta tener icono propio en `STORE_LINK_ICONS`. En el resumen semanal cada línea se decide por el dominio de su enlace (Amazon, AliExpress y Steam con su logo; el resto, el genérico). Proceso para añadir iconos: [`docs/guides/TELEGRAM-EMOJIS.md`](docs/guides/TELEGRAM-EMOJIS.md).

## 2026-11-22 · Posts de redes sin aviso genérico y catálogo de Coolmod más limpio

- **Aviso de afiliación**: el post de Telegram de los chollos de Awin/Tradedoubler añadía «Enlace de afiliado: podemos recibir una comisión…», sembrado por defecto en todos los programas. La migración `20261122120000` lo vacía donde seguía el texto sembrado; el campo «Aviso adicional del programa» queda para la tienda que exija un texto propio.
- **Términos partidos del feed**: Coolmod entrega «PC Ie», «NV Me», «5600M Hz», «AS Rock», «G.S Kill», «H GiG»… (comprobado en el CSV original). `fix_split_terms` los recompone al leer el feed; la sincronización siguiente corrige el catálogo.
- **Descripción al importar**: si la IA no responde, la descripción larga es un resumen por frases (500 caracteres) en lugar de la ficha completa de la tienda. Con IA, se mantiene el resumen en viñetas (probado en producción con el Samsung M70H).
- **Enlace afiliado verificado**: `tidd.ly` (Link Builder de Awin) → `awin1.com` con el programa 124624 y nuestro ID de publisher → ficha exacta en coolmod.com con `awc` (atribución).

## 2026-11-21 · Coolmod activo en Awin y textos con IA para las redes

- **Coolmod (Awin) en marcha**: adhesión `joined`, programa habilitado (web y Telegram), feed «Predeterminado» (12.995 productos) sincronizado y contrastado con un producto real. Primera validación en vivo del parser de Awin (TD-46). Samsung ES también aceptado (sin habilitar); Fnac rechazado.
- **Autocompletar de Awin / Tradedoubler con IA**: tras importar del catálogo, el editor pide a `POST /v1/products/enrich` (solo admin, 10/min) la descripción corta, la larga, el post de Telegram y la categoría, con el mismo enriquecedor que Amazon (`EnrichProductUseCase`). No pisa lo escrito a mano. El precio anterior sigue siendo manual: el feed no trae una referencia válida.
- **Runbook**: la sincronización de feeds solo descubre los de programas habilitados (habilitar antes).

## 2026-11-21 · Ficha del chollo sin desplazamiento lateral en el móvil

- **Causa**: la rejilla móvil de la ficha (`.product-layout`, `src/styles.css`) usaba `grid-template-columns: 1fr`, que equivale a `minmax(auto, 1fr)`: la columna crecía hasta el ancho intrínseco de la galería (carrusel de miniaturas) y la página se desplazaba de lado. A 360 px la página medía 436 px para 345 px útiles; se cortaban el aviso «Termina» y el borde de la galería.
- **Corrección**: `minmax(0, 1fr)`, que limita la columna al ancho disponible. La cabecera de «Chollos relacionados» puede saltar de línea para que un nombre de categoría largo («VER MÁS DE …») no desborde.
- **Verificado** con la ficha real a 360, 390 y 414 px (ancho de página igual al de la pantalla) y en escritorio (2 columnas, sin cambios). Queda abierto el desborde de la cabecera a 320 px con sesión iniciada (TD-63).

## 2026-11-21 · Preguntas frecuentes en su página y ficha compacta en el móvil

- **Preguntas frecuentes**: fuera de la portada (quedaban mal al final del feed) y a `/preguntas-frecuentes`, enlazada en el pie (INFO), en el sitemap y en `/llms.txt`, con 6 preguntas nuevas: el resumen de la semana, las novedades desde la última visita, qué significa el descuento, cambios de precio, dónde se compra y el canal de WhatsApp. El `FAQPage` va con ellas; la portada ya no lo publica. «Sobre nosotros» enlaza a la página en lugar de repetirlas.
- **Ficha del chollo en el móvil**: los bloques de arriba estaban muy separados porque las utilidades de Tailwind (`gap-8`, `mb-3`…) sumaban huecos al «aplanar» el resumen. Ahora una regla fuera de las capas marca el espaciado: título, precio, tienda, fin de oferta y botón van juntos.

## 2026-11-21 · Más populares fuera, títulos limpios, novedades y resumen semanal

- **«Más populares» fuera** de la portada, el menú y `/explorar`: ordenaba por votos y, con todo a 0, mostraba chollos sin criterio. Un `?sort=popular` antiguo funciona como «más recientes».
- **Títulos**: normalización al publicar y editar (`deals/domain/titles.py`), conservadora con modelos, siglas y marcas, y probada con los 354 títulos reales. Limpieza de los ya publicados con `scripts/normalize_titles.py` (simula por defecto; `--apply` escribe y genera un informe antes/después). Los slugs no cambian.
- **Novedades desde tu última visita**: contador «N nuevos» junto a «Inicio» y separador en la portada, sin cuenta (`localStorage`). Endpoint `GET /v1/deals/new-count`.
- **«Los chollos de la semana»**: domingos a las 22:30 al canal Admin (Telegram + WhatsApp), top 10 por descuento de los activos de la semana. Vista previa y envío manual para admins en `/v1/telegram/weekly-digest`. `WEEKLY_DIGEST_ENABLED` (true por defecto).
- **«Top de la semana» en la portada**: el lateral muestra en vivo el mismo ranking que el resumen del domingo (10 activos con más descuento de la semana, con número, foto, precio, descuento y etiqueta «Nuevo» si es de las últimas 24 h). `GET /v1/deals/weekly-top`.
- **Collage del resumen**: una imagen vertical 1080×1296 (5:6: Telegram recorta en el chat las más altas que ~3:4) con el número, la foto, el precio y el descuento de cada chollo en grande (los títulos van en el texto, cada uno con su número en emoji 1️⃣–🔟). Va en el mismo mensaje que el texto, como pie de foto, igual que los chollos: el texto se recorta hasta caber en los 1024 caracteres de Telegram (primero se acortan los títulos para conservar el precio anterior, en el formato «34,99 € | -73 % | antes: 129,99 €»; los enlaces siempre enteros). La versión WhatsApp lleva el texto completo. La genera Pillow con la tipografía de la web (Space Grotesk, OFL, en `buenchollo-api/app/assets/fonts`). Si falla, el texto sale igual. Vista previa para admins en `GET /v1/telegram/weekly-digest/image`.
- Revisión de código antes del merge: visita mantenida al navegar, reglas de afiliación en el resumen, semana alineada entre etiqueta y consulta, siglas con guion y marcas en los títulos, y el contador visible en el móvil.

## 2026-11-21 · Rótulo de neón del Black Friday

- **Desplegado** (PR #91, que incluye la #92; merge `3fe1ee2`, 2026-11-21 00:04): CI de `main` en verde y Workers Builds en verde; solo cambia la web (Cloudflare Worker), sin tocar el NAS. Verificado: la portada y `/black-friday` sirven el rótulo (`neon-sign`) y `/black-friday` da 200.
- **Qué es**: el hero plano de campaña pasa a ser un rótulo de neón de escaparate sobre pared de ladrillo, siempre oscuro (también en tema claro). «BLACK FRIDAY» en tubo magenta con encendido parpadeante al cargar y zumbido ocasional; cuenta atrás en tubos cian (días, horas, min y seg, los segundos en magenta) y CTA de neón. Respeta `prefers-reduced-motion`.
- **Dónde**: portada (`h2`, enlace a la landing) y cabecera de `/black-friday` (`h1`, CTA de Telegram), ambos con `CampaignHero` (`src/features/campaigns/`), que acepta `headingLevel` y `cta`. Estilos `.neon-sign*` en `src/styles.css`.
- **Cuenta atrás**: `CampaignCountdown` avanza cada segundo (antes cada 30 s) con `role="timer"` y el texto accesible de `formatCountdown`. En el servidor pinta guiones con la misma caja: sin saltos de diseño ni desajuste de hidratación. `countdownTo` (`src/lib/campaigns.ts`) devuelve también `seconds`.
- **Dependencia nueva**: `@fontsource/monoton` 5.3.0 (fuente Monoton alojada en la propia web, solo el subconjunto latino, ~16 KB).
- **Más compacto** (`83bc07d`, PR #94): pasa de unos 450 px de alto a unos 200 px; «BLACK FRIDAY» en una línea y tubos de la cuenta atrás más pequeños.
- **Tests**: `campaigns.test.ts` cubre los segundos en `countdownTo`; tests, `tsc` y ESLint en verde; revisado en local en escritorio.

## 2026-11-20 · Versión WhatsApp de las publicaciones y fuente `whatsapp` en la analítica

- WhatsApp no tiene API oficial para publicar en Canales: la publicación es semiautomática, sin riesgo de baneo. **Cada publicación de Telegram genera dos envíos**: el post de Telegram y, a continuación, su versión WhatsApp al **canal Admin** (nunca al público), en texto plano y con la misma imagen, lista para copiarla al Canal de WhatsApp desde el móvil. Aplica al panel (chollos y propuestas), a las publicaciones programadas y a la republicación de los avisos de bajada. Si el segundo envío falla, la publicación de Telegram no se ve afectada.
- Plantilla WhatsApp (`telegram/application/whatsapp_formatter.py`): emojis estándar en lugar de los premium animados (🍄→🔥, 💶→🏷️, 💰→💸, 🛒→👉, ✏️→📝, ⚠️→⏰, 🔗→🌐), negritas `*...*` en título, precio y ahorro, sin hashtags y enlace visible a `https://buenchollotech.com/whatsapp`. Envío: `whatsapp_copy.send_whatsapp_copy` (si la foto falla reintenta solo con texto).
- API: `POST /v1/telegram/generate` devuelve `whatsapp_text`; `POST /v1/telegram/whatsapp-text` convierte el texto editado; `POST /v1/telegram/notify` acepta `whatsapp_text` (la versión editada en el panel) y responde `whatsapp_sent`.
- Web: botón «WhatsApp» con su logo junto a «Telegram» en la barra de navegación (que pierde la flecha) y «Canal de WhatsApp» en el menú lateral; enlace en `WHATSAPP_URL` (`src/lib/site.ts`).
- Panel: bloque «Versión WhatsApp» sincronizado con el texto de Telegram (deja de sincronizarse si se edita a mano), botones Copiar y Compartir (hoja de compartir del móvil con imagen y texto; si no, `wa.me`).
- Analítica: ruta `/whatsapp` → `/?utm_source=whatsapp&utm_medium=social&utm_campaign=canal`, nueva fuente `whatsapp` (también referentes `wa.me`/`whatsapp.com`) y fila propia en el panel de analítica. Alembic `20261120130000` (CHECK de `analytics_events.source`).

## 2026-11-20 · Retención: tarjetas limpias, Black Friday e histórico de precios

- **Desplegado** (PR #88, que incluye la #89; merge `e735ab5`): CI en verde (12/12), backup previo con `db-backup` (`bct-prod-20261120T223044Z.dump`, 1,7 MB, 72 tablas con datos), share en `main` por fast-forward y `docker restart buenchollo-api buenchollo-scheduler`, sin rebuild porque no cambian dependencias. Alembic aplicó `20261120120000` (`price_history`) y `20261120130000` (fuente `whatsapp`). Verificado: `/health` y `/health/ready` dan 200, la semilla cargó 354 puntos (uno por listing con precio), `GET /v1/catalog/products/{id}/price-history` responde, y la portada muestra el hero de Black Friday sin pestañas ni votos en las tarjetas. `/black-friday` da 200 y aparece en el sitemap.
- **Contexto**: un informe de retención detectó el efecto «web vacía» (todas las tarjetas con 0°, 0 comentarios y «Votar producto» sin votos), ninguna página para el Black Friday (27-nov) y ningún dato de precio propio.
- **Tarjetas**: sin temperatura, voto de producto ni comentarios; se mantienen en la ficha. Se elimina `useMyVotes` (una petición menos por listado). El CTA unificado es «Ir a la oferta».
- **Portada**: sin pestañas «Más populares / Nuevos / Mayor descuento» («popular» ordenaba por temperatura, con todo a 0); siempre los más nuevos. Un `?sort=` antiguo se ignora.
- **Black Friday**: landing `/black-friday` (≥ 20 % de descuento, cuenta atrás, Telegram, FAQ y JSON-LD, en el sitemap) y hero de campaña en portada hasta el final del Cyber Monday (30-nov). La fase se calcula con la hora del loader para que el servidor y el cliente coincidan.
- **Histórico de precios** ([ADR-020](docs/adr/ADR-020-historico-de-precios.md)): tabla `price_history` (Alembic `20261120120000`, aditiva y con semilla desde `product_listings`). La alimentan la revisión diaria (solo precios con stock) y las altas y ediciones de chollos de cualquier tienda. Endpoint `GET /v1/catalog/products/{id}/price-history`. Riesgo asumido por Pedro: la licencia de Amazon Afiliados limita guardar sus precios a 24 h.
- **Revisión de código** antes del merge: corregidos el falso mínimo por edición manual, los puntos con la tienda equivocada tras cambiar un chollo de tienda, los precios sin stock, la lógica en el router, la carga del histórico completo por petición, el upsert fila a fila del job, el desajuste de hidratación del hero, el texto «más de» frente a «al menos» y el código duplicado o sin uso.

## 2026-11-18 · SEO, documentación y correcciones de la auditoría

- **SEO y búsqueda con IA** (PR #85, desplegado y verificado en producción): 404 reales, módulo `src/lib/seo` con cabeceras y datos estructurados en todas las páginas, categorías con texto propio y fuera del índice si están vacías, paginación rastreable, sitemap con imágenes, `/llms.txt` dinámico, feed RSS de chollos, `robots.txt` con bots de IA, página «Sobre nosotros», logo de 588 KB a 7 KB y fuentes propias. Informe: [`docs/project/13-seo.md`](docs/project/13-seo.md).
- **Documentación**: eliminados `docs/archive`, `docs/superpowers`, `docs/reference` y notas de cambios (≈ 10 800 líneas), `PROJECT_STATUS.md` condensado, índices y enlaces verificados, y datos operativos y personales retirados del repositorio público (IP, usuario y clave del NAS, rutas, correos).
- **Auditoría**: corregidos AUD-01, 06, 07, 08, 09, 13, 14, 15, 16, 20, 21, 24, 25 y 26, más los bajos de seguridad, el código muerto y el scheduler (hora de Madrid; antes UTC, así que el resumen de alertas pasa a salir a las 21:00 españolas y la revisión de precios a la hora configurada en hora española); parciales AUD-02, 03, 04, 10, 17, 18 y 22. Estado por hallazgo en el § 9 del informe; pendientes en TD-52 a TD-62.
- **Operación nueva**: servicio `db-backup` (copia diaria validada), monitor de disponibilidad en GitHub Actions y protección de rama en `main`.

## 2026-11-18 · Auditoría técnica completa (enfoque comprador)

- Revisión de arquitectura backend y frontend, seguridad, calidad de código, testing, CI y operación, con verificación de todos los hallazgos altos contra el código y, en solo lectura, contra producción. Informe: [`docs/project/12-auditoria-tecnica-2026-11.md`](docs/project/12-auditoria-tecnica-2026-11.md).
- Métricas: backend 83 % de cobertura (812 unitarios + 59 de integración), frontend 38 % (492 tests), `pip-audit` y `npm audit` limpios (salvo TD-50), una sola cabeza de Alembic, bundle inicial de 776 kB.
- Veredicto: código sólido (arquitectura y seguridad altas); operación débil. Ocho hallazgos de prioridad alta: registro de modelos de Alembic sin seis tablas (AUD-01), despliegue sobre la copia de trabajo (AUD-02, TD-31), backups manuales (AUD-03), sin alertas de caída (AUD-04), token del túnel (AUD-05, TD-21), `main` sin protección de rama (AUD-06), *soft 404* en producción (AUD-07) y logo de 588 KB (AUD-08).

## 2026-11-18 · Aviso de bajadas al canal Admin solo para chollos de hace 10 días o más

- La revisión diaria seguía avisando de bajadas de chollos publicados hace 4 días, lo que llevaba a repetir contenido reciente en Telegram. Ahora `ReactivationNotifier` solo avisa al canal Admin si el chollo se publicó hace al menos 10 días (`REPOST_MIN_AGE`): cuenta la última publicación registrada en Telegram o, si no la hay, el alta en la web (`created_at`). El aviso incluye la línea «🗓️ Última publicación en Telegram: dd/mm/aaaa (hace N días)». Se mantiene el antispam de 7 días; las alertas de usuario y la actualización del precio en la web no cambian. Un chollo caducado que vuelve a estar en oferta ya pasaba a `active` (sin cambios). Ver ADR-017 § 4.
- **Corrección (PR #84): la última publicación cuenta en cualquier canal.** En producción las 119 publicaciones registradas son del canal Admin (se publica allí y se reenvía al oficial), pero el aviso de bajadas, el bloque «Último envío» de «Editar chollo» y el panel de Telegram solo buscaban envíos a canales públicos, así que nunca encontraban ninguno: el aviso usaba siempre el alta en la web y regeneraba la publicación. Ahora `TelegramPublicationRepository.latest_for_deal` y `telegramApi.latestPublication` toman el último envío de cualquier canal (los avisos de la revisión de precios no se registran). Ejemplo: el AOC Q27G42XE se dio de alta el 10/11 y se publicó por programación el 16/11; ahora cuenta el 16/11.

## 2026-11-18 · Borrador de Telegram en «Editar chollo», chollos antiguos y borrado desde la ficha

- **Desplegado** (PR #79, #80 y #81; merge final `325573f`): backup previo `pg_dump -Fc` validado con `pg_restore -l` (`~/backups/buenchollo/bct-prod-pre-telegram-draft-20261118T094553Z.dump`, 1,7 MB, 72 tablas con datos; SHA-256 `1d7ecc39…a7fd71fa7d0b8`), share en `main` por fast-forward y `docker restart buenchollo-api buenchollo-scheduler` (sin rebuild: sin dependencias nuevas). Alembic aplicó `20261118120000`. CI de las tres PR en verde (6/6).
- **Pruebas en producción**: `/health`, `/health/ready`, sitemap, portada y ficha 200; los endpoints admin nuevos sin sesión 401; el detalle público no expone `telegram_text`; los bundles publicados contienen la sección nueva y el botón ELIMINAR. Dentro del contenedor de producción (solo lectura): la DJI Osmo Pocket 3, fuera de los 200 más recientes de 271 chollos, se carga por id con `DealAdminResponse`; el copy con IA sale completo con Automático y OpenAI (~1–12 s, 227–350 caracteres).
- **Hallazgos de las pruebas, corregidos en #80/#81**: con `max_tokens=300` los modelos gratuitos que razonan devolvían la frase cortada, y sin `max_tokens` OmniRoute rechaza las peticiones de texto (400). Queda `COPY_MAX_TOKENS = 2000`. El motor «OmniRoute» solo con modelos gratuitos suele agotar su límite de 3,5 s por modelo al escribir el copy; el botón avisa y usa la descripción corta (TD-51). Para este botón, usar «Automático».

- **Contexto**: la revisión diaria de precios avisaba de bajadas de chollos que luego no se podían abrir en Admin → Chollos. Causas: el formulario se pinta encima de la tabla sin hacer scroll (desde una fila de abajo parecía que EDITAR no hacía nada) y `?edit=<id>` buscaba el chollo en el listado, que solo trae los 200 más recientes.
- **Editar**: `GET /v1/deals/admin/{id}` carga cualquier chollo por id, y el formulario se lleva a la vista al abrirlo. El conflicto de importación de Awin/Tradedoubler también abre el chollo existente por id.
- **Publicación Telegram en Editar chollo** (`DealTelegramDraftSection`): muestra el último envío registrado (con opción de reutilizarlo con el precio actual) y genera un borrador con el motor de IA elegido (`AiProviderSelect`, compartido con el autocompletado). El borrador se guarda en `deals.telegram_text` (migración aditiva `20261118120000`), que solo devuelven los endpoints admin (`DealAdminResponse`). «Publicar en Telegram» abre el panel con ese texto sin regenerarlo. `POST /v1/telegram/generate` acepta `ai_copy`, `provider` y `copy_context`: la IA reescribe solo la línea ✏️ (`TelegramPostGenerator.generate_copy`, 60 s máximo, con la descripción si falla) y la plantilla pone precio, ahorro, enlace y fecha de fin. Reglas del copy en un único sitio (`TELEGRAM_COPY_RULES`). Las programaciones copian su texto al chollo.
- **Ficha pública del chollo**: botón ELIMINAR para admins, con confirmación (mismo `DELETE /v1/deals/admin/{id}`; las FK borran en cascada votos, comentarios, favoritos, notificaciones, programaciones y publicaciones, y la propuesta de usuario queda desvinculada).
- **Documentación**: el proyecto deja de presentarse como Trabajo Fin de Máster. Eliminados `docs/master/` y `presentacion/`, y limpiadas las referencias en README, ADRs, `docs/project`, agentes y memoria. El workflow `documentar-decision-tecnica-pfmaster.md` pasa a `documentar-decision-tecnica.md`. Corregidos los enlaces relativos rotos de `docs/archive/`.
- **CI (auditoría de dependencias)**: el job de seguridad empezó a fallar por un aviso high nuevo de `picomatch` (GHSA-fc5q-39xc-vjpf) sin versión corregida, que llega solo por herramientas de build. `npm run audit:prod` (`buenchollo-web/scripts/audit-prod.mjs`) sustituye a `npm audit --omit=dev --audit-level=high`: sigue fallando con cualquier high/critical, salvo los aceptados en `audit-allowlist.json` con motivo y fecha de revisión, y falla también si una excepción vence. TD-50.

## 2026-11-08 · Awin y Tradedoubler en el editor de chollos (en producción, sin tiendas aprobadas)

- **Desplegado** (PR #78, merge `c47269c`): API y scheduler recreados, Alembic `20261108120000`, job `run_awin_feed_sync` activo. Credenciales de las dos redes en el `.env` del NAS. Todas las tiendas siguen `pending` (Awin) o sin feeds (Tradedoubler) y deshabilitadas. Para activarlas cuando aprueben: `docs/guides/AFFILIATE-ACTIVATION-RUNBOOK.md` (incluye `scripts/check_affiliate_status.py`, comprobación de solo lectura que se ejecuta en el contenedor de producción).

- Pegar una URL de una tienda de Awin/Tradedoubler en Admin → Chollos detecta tienda y programa, comprueba configuración y adhesión, busca el producto en una fuente autorizada (catálogo local de feeds Awin / Products API de Tradedoubler), obtiene el enlace afiliado oficial y rellena el editor como **borrador**, con procedencia, antigüedad, campos pendientes, candidatos y conflictos con lo editado a mano. «SOLO ENLACE» genera solo el enlace. Nada se publica al pegar. Nueva pantalla Admin → Afiliación (registro de programas, feeds, adhesión). Publicar exige precio anterior con evidencia (un PVP no vale), envío, imagen autorizada, programa `joined` y dato fresco (`PublicationGuard`, también en Telegram). Amazon sin cambios. ADR-019, guía `docs/guides/AFFILIATE-NETWORKS.md`.
- Migración `20261108120000` (aditiva: `affiliate_programs`, `affiliate_feed_products`, columnas de procedencia en `deals`; programas sembrados sin verificar y deshabilitados). Sin dependencias nuevas. Job diario `sync_awin_feeds` en el scheduler (no hace nada sin credenciales).
- Verificado: 788 tests unitarios + 59 de integración (Postgres local), migración arriba/abajo sobre el esquema real copiado, smoke en vivo contra la API local (estados reales sin credenciales, bloqueo de publicación, SSRF, Amazon Creators API real), 484 Vitest, TypeScript, ESLint, build SSR y E2E (5, móvil y escritorio). **Sin validar en vivo con Awin/Tradedoubler**: faltan credenciales y aprobaciones (TD-46).

## 2026-11-08 · Revisión de afiliación previa a producción

Awin y Tradedoubler revisados con regresiones para campos opcionales de API, envío cero, selección de feeds, hosts de seguimiento, importación deshabilitada, NaN y esquema CSV incompatible. Token de ambas redes validado; sin feeds de las tiendas objetivo accesibles. Se conserva el bloqueo por adhesión y los programas deshabilitados. Pendientes: TD-46 a TD-49 y validación real por tienda. Detalle y hallazgos: [`docs/guides/AFFILIATE-NETWORKS.md`](docs/guides/AFFILIATE-NETWORKS.md). Frontend: 484 Vitest, 37 E2E, typecheck/lint y build; integración PostgreSQL con esquema ORM: 59 correctos.

## 2026-11-08 · Tarjetas de chollo con la distribución de un listado de chollos

- Petición de Pedro (referencia: tarjetas de Chollómetro): las tarjetas se veían vacías. Nuevo orden en `DealCardView`: arriba votos del chollo y «Votar producto» con «Publicado hace X» a la derecha; título; línea de precio actual, anterior tachado y descuento en verde muy visible (`.deal-discount`, claro y oscuro), seguido de «Disponible en <tienda>» y «Compartido por <usuario>» si lo ha propuesto la comunidad; descripción en dos líneas; abajo comentarios, compartir y guardar a la izquierda e «Ir al chollo» a la derecha. El descuento sale de la foto (ya no se repite). En móvil (feed) la fila de votos y la de acciones ocupan todo el ancho y la foto queda junto a título y precio; separadores verticales solo en la tarjeta horizontal desde 900 px. Sin cambios de API.
- Verificado con Playwright en 320/375/390/640/1280 px y ambos temas (sin elementos fuera de la tarjeta ni scroll horizontal), tarjeta vertical a 290 px y tarjeta con autor. 475 Vitest, TypeScript, ESLint sin errores y build SSR.

## 2026-11-07 · Incidente: el autocompletado de Amazon no encontraba productos

- Tras desplegar la revisión general, el panel respondía «No se ha encontrado el producto de Amazon» con enlaces `link.amazon`. Causa: la nueva validación de cada salto de redirección (SSRF) no conocía `amzlinks.in`, el salto intermedio real de `link.amazon` (`link.amazon/<id>` → `amzlinks.in/<id>` → `www.amazon.es/dp/...`). Antes solo se validaba la URL final. Corregido añadiendo `amzlinks.in` a `_ALLOWED_HOSTS`, con test de regresión de la cadena real; comprobado contra el enlace real (resuelve `B0H7X5D6QN`). Lección: al endurecer una integración externa, probar con enlaces reales antes de desplegar, no solo con mocks.

## 2026-11-07 · Fotos cuadradas en las tarjetas de chollos

- Petición de Pedro: en la tarjeta horizontal (portada, categorías y explorar) la foto era una tira estrecha estirada a toda la altura. Ahora es un cuadrado blanco con esquinas redondeadas y borde suave, centrado en su columna: 114 px en móvil y 198 px desde 640 px (`.deal-feed-grid .deal-card > .deal-card-media` en `styles.css`, sin cambios de componente). Ajuste posterior: la regla `.deal-card > a:first-child { margin-bottom: 0 }` era más específica y anulaba el margen inferior, así que la foto quedaba ~13 px más baja; ahora el margen es igual arriba y abajo en todos los anchos. Verificado con Playwright en 320/375/390/640/1024/1280 px y ambos temas: imagen 1:1, dentro de la tarjeta y sin scroll horizontal.

## 2026-11-07 · Revisión general: seguridad, correcciones y coherencia (desplegado)

- **Seguridad.** (1) `POST /v1/products/preview-from-url` exige `require_admin` (cierra **TD-23**): era anónimo y cada llamada gastaba cupo de Amazon Creators y del motor de IA; solo lo usa el panel. (2) La resolución de acortadores de Amazon validaba la URL final, pero `urlopen` ya había seguido las redirecciones por su cuenta: ahora se valida host y destino **en cada salto** (`_AllowlistRedirectHandler`). (3) Las excepciones de `requests` contra la Bot API incluyen `…/bot<TOKEN>/…` y llegaban a logs, Sentry y `last_error` (visible en el panel) vía `logger.exception`/`raise_for_status`: `TelegramBot._redact` sustituye el token. (4) La pre-descarga de imágenes para Telegram no tenía control de destino ni de tamaño: ahora solo `http(s)` a IP pública, redirecciones revalidadas (máx. 3) y corte a 10 MB. (5) La validación remota del JWT (`supabase.auth.get_user`, síncrona) se ejecuta en un hilo y no bloquea el event loop.
- **Bug: el resumen nocturno de alertas por correo nunca funcionaba** (cierra **TD-26**, peor de lo documentado). La consulta usaba `Deal.is_active` (no existe) y fallaba antes de empezar; además leía `deal.price`/`original_price`/`discount`/`asin`, `branding.base_url` (es `site_url`) y hacía lazy-load de `deal.store` en async. Reescrito con los campos reales, `selectinload`, chollos `active` publicados en 24 h y el mismo `matches_alert` de las alertas in-app (antes duplicaba unas reglas incompletas: sin descripción, marca ni subcategoría). Logs solo con `user_id` (sin email). Tests con modelos ORM reales.
- **Robustez y modularidad.** **TD-19**: un fallo de cableado del worker de tareas programadas ya no se traga como «fallo global» y se propaga a APScheduler/Sentry. **TD-32** (parcial): la limpieza de la URL de Supabase vive en `Settings.supabase_base_url`. **TD-38 b**: hook `useRequireLogin` para las páginas privadas (alertas, nueva alerta, favoritos, notificaciones, perfil) y redirección del panel admin y del bloque de alertas con `?redirect=` a la página actual. Imports sin usar eliminados (ruff F401).
- **Despliegue:** PR #71 (merge `e35c950`) y #72 (`2a29d8b`, podio: números dentro del cajón, «Top <categoría>» entre las flechas, banner de ~267 a 209 px en escritorio y cabecera sin desbordamiento entre 640 y 767 px). CI de `main` verde en ambas; share en `main` por fast-forward; `docker restart buenchollo-api buenchollo-scheduler` (sin rebuild: sin dependencias ni migraciones). Tras el reinicio: `/health`, `/health/ready`, tops y sitemap 200; `preview-from-url` sin sesión 401 (antes 200); la web sirve el banner nuevo.
- **Banner de tops:** el loader de portada depende de `sort`/`page`, así que cada cambio de filtro o página repetía 7 peticiones; ahora el navegador reutiliza el resultado 60 s (el SSR sigue consultando en cada carga). Quitado un fragmento vacío del botón de pausa eliminado y el BOM de `bannerTops.ts`.
- **Verificación:** CI de `main` (PR #68–#70) en verde antes de empezar; el único fallo del día fue un fallo puntual de gitleaks ("stderr is not empty"), resuelto al relanzarlo. Tras los cambios: 707 tests backend sin integración + 58 de integración sobre PostgreSQL local (antes 689 + 58), 473 Vitest (antes 468), TypeScript, ESLint sin errores (9 avisos de shadcn, antes 10), build SSR, `npm audit --omit=dev` y `pip-audit` sin vulnerabilidades. Sin cambios de API pública (salvo el 401/403 de `preview-from-url` sin admin), base de datos ni dependencias.

## 2026-11-07 · Banner de tops comunitarios en portada (desplegado)

- Podio con productos reales de los tops por categoría, fondos de tema claro/oscuro, rotación cada 5 s con flechas y diseño compacto mobile-first. Fondo blanco completo en las imágenes de categoría. PR #68, #69 y #70; CI verde y verificado en producción. Descripción vigente en [`11-current-state.md`](docs/project/11-current-state.md).

## 2026-11-06 · Rediseño de descubrimiento y tops de productos (desplegado)

- Portada con banner de voto, feed de tarjetas horizontales y módulos laterales de chollos y blog; navegación y directorio visual de categorías renovados. Loaders SSR para portada y categorías. Diseño comprobado a 390 y 1440 px sin desbordamiento.
- ADR-018: todos los productos públicos de cada categoría/subcategoría compiten automáticamente; podio de tres y lista hasta diez. Voto positivo reversible por usuario autenticado en `product_top_votes`, migración `20261107120000`. Borradores excluidos. Tres endpoints nuevos en `/v1/catalog`.
- Voto de producto también en tarjeta y ficha de chollo, con estado compartido en el cliente. Revisión completa del lote: FK `product_top_votes.user_id → profiles` en cascada, índice redundante eliminado, lógica de voto unificada, CSS deduplicado y errores de loaders registrados.
- Validación local: 689 tests backend sin integración y 56 de integración sobre PostgreSQL 17, 463 Vitest, 33 Playwright, build SSR, TypeScript y lint sin errores. Migración aplicada únicamente a la base de `local-env`. Descripción vigente en [`11-current-state.md`](docs/project/11-current-state.md) y [ADR-018](docs/adr/ADR-018-tops-comunitarios-productos.md).
- **Despliegue:** CI de la PR verde (6/6); backup `pg_dump` validado en el NAS (`~/backups/buenchollo/bct-prod-pre-tops-20261106T173021Z.dump`); merge `477166f` en `main`; rebuild de `buenchollo-api` y `buenchollo-scheduler`; Alembic aplicó `20261107120000` (FK a `profiles` en cascada y RLS comprobados en la base). `/health`, `/health/ready`, `/v1/catalog/tops/monitores` y `/v1/deals/sitemap` responden 200; voto sin sesión 401; la web sirve el top y los chips de voto.
- **Siguiente desarrollo pendiente:** definir puntos por acciones, límites contra abuso y recompensas. Requiere diseño de producto independiente.

*Actualización de producción: 2026-11-06 — Catálogo permanente y registro de Telegram desplegados en web, API y scheduler (merge `3d9c1d9`). CI de `main` en verde; migraciones aplicadas hasta `20261106120000`.*

## 2026-11-06 · Despliegue del catálogo y Telegram en el NAS

- Con autorización de Pedro, backup previo `pg_dump -Fc` de producción realizado con cliente PostgreSQL 17 y validado con `pg_restore -l`: `<RUTA_BACKUPS>/bct-prod-pre-catalog-20261106T151117Z.dump` (1,3 MB; SHA-256 `f0ed54e242d07f860cdd713e649766f1a57cf5bf9296ad05d29c90472b75f8b4`). No se mostraron credenciales.
- Copia del share limpia en `main`, actualizada por avance rápido a `3d9c1d9`. `docker-compose build && docker-compose up -d` reconstruyó y reinició API y scheduler; el túnel volvió a arrancar. Alembic confirma `20261106120000 (head)`.
- Producción: `/health`, `/health/ready` y `/v1/deals/sitemap` responden 200; API `healthy`, scheduler y túnel activos. Backfill: 152 `products`, 152 `product_listings` y 152 `deals`; `telegram_publications` empieza en 0. `price_check` está habilitado y diario, con umbrales 5 % / 30 días / 5 %; `TELEGRAM_ENABLED=True`.
- [CI de la PR #65](https://github.com/Zambudio/buenchollo-app/actions/runs/42224606927) y [CI del merge a `main`](https://github.com/Zambudio/buenchollo-app/actions/runs/42225036896) correctas. Queda observar la primera ejecución diaria y sus posibles avisos reales al canal Admin.

## 2026-11-06 · Registro de publicaciones de Telegram y aviso con la publicación corregida (en `develop`)

- **Petición de Pedro tras ver los avisos en el canal Admin**: guardar cómo se publicó cada chollo en Telegram y, cuando vuelve a estar en oferta o baja de precio, mandar al canal Admin el aviso **y después la publicación anterior con el precio corregido**, lista para reenviar tras comprobar la oferta. La web actualiza el precio sola.
- Nueva tabla `telegram_publications` (migración `20261106120000`): texto exacto, imagen, canal, origen (`panel`/`scheduled`), `message_id` de Telegram y precios del chollo al publicar. La registran el panel (`POST /telegram/notify`, ahora con `deal_id`; si el formulario no está guardado, se asocia por ASIN) y el worker de chollos programados. `GET /v1/telegram/publications?deal_id=`; el panel muestra la última publicación y permite reutilizar su texto.
- El aviso al canal Admin son dos mensajes: «🔁 Vuelve a estar en oferta» / «📉 Ha bajado de precio» con el precio de antes y el actual, y la última publicación pública con precio, ahorro y fecha de fin corregidos (`telegram/application/reprice.py`, respeta el texto editado a mano) o una nueva si nunca se publicó. Nuevo: aviso de **bajada de precio** en ofertas activas (≥ `price_drop_percent`, 5 % por defecto; la bajada pasa a ser su precio de oferta).
- **Incidente corregido**: Telegram no estaba apagado en local ni en los tests. `bct-local` ponía `TELEGRAM_*=''` (PowerShell borra las variables vacías) y `Settings` leía el `.env` real, así que la prueba local del 05/11 y un test de integración enviaron 5 avisos reales al canal Admin (datos de la copia local; producción no estaba afectada). Nuevo interruptor `TELEGRAM_ENABLED` (false en `local-env` y `conftest.py`).
- Verificación: 677 pruebas backend unitarias, 57 de integración (esquema tipo CI) más las del catálogo y publicaciones sobre el esquema real, 454 de frontend; revisión real en local con Telegram apagado (`/telegram/channels` vacío; 20 cambios de oferta solo en el log) y vista de los dos mensajes con un bot falso sobre datos reales.

## 2026-11-06 · Catálogo permanente, Fase 1 (desplegado después)

- **Los chollos ya no se borran.** Fuera el job de las 03:00 (`clean_expired_deals`) y el borrado de la revisión de precios. `price_check` pasa a **diaria y activa**: actualiza precio y stock de todo el catálogo de Amazon, termina la oferta (`expired` + motivo) si sube, se agota, deja de estar rebajada o desaparece, y la **reactiva** si vuelve (con histéresis por motivo). Al reactivar se avisa al **canal Admin** de Telegram (nunca al oficial; antispam de 7 días salvo precio menor); la web la muestra sin aprobación. Única eliminación automática: tienda sin disponibilidad confirmada durante 30 días (si el producto no tiene más tiendas, se eliminan producto y chollos). Volver a dar de alta un producto conocido reactiva su chollo de siempre. Decisión en **ADR-017**.
- Modelo: módulo `catalog` con `products` y `product_listings`; `deals` gana `product_id`, `listing_id`, `offer_end_reason`, `offer_price`, `last_price_check_at` y `admin_notified_*`. Migración `20261105120000` reversible con backfill por tienda + ASIN (local: 157 chollos → 157 productos, sin pérdida de votos). Amazon: solo precio vigente, sin histórico.
- Web: la ficha de un chollo sin oferta explica el motivo y solo da el precio actual si se comprobó en ≤ 24 h; las activas muestran cuándo se comprobó; schema.org según el motivo; el sitemap incluye los `expired`. Panel de tareas con vista previa de transiciones, sin «Restaurar» y con mínimo de descuento y días de purga.
- Hallazgos de la prueba real contra Amazon (corregidos con test): 429 por lotes sin pausa (ahora ~1 petición/s y un reintento), un `external_id` no-ASIN tumbaba su lote con un 400 (ya no se consultan), la regla de reactivación por descuento de la tienda convertía subidas en «vuelve a estar en oferta», y borrar un chollo a mano dejaba su producto huérfano. Además: `is_task_due` desplazaba una hora al día las tareas diarias y `conftest.py` (`override=True`) mandaba los tests de integración a producción aunque se exportase `DATABASE_URL` (ahora gana lo exportado).
- Revisión final independiente de toda la rama: 0 críticos, 6 importantes corregidos con test (reactivar arrastraba la fecha de fin pasada; reactivación de ofertas ya vencidas; worker y panel podían ejecutar la revisión a la vez → marca `running_since` y 409; transacción abierta durante la consulta a Amazon; `external_id` > 64 caracteres podía tumbar la migración al arrancar; una respuesta vacía de Amazon terminaba el lote entero) y además productos huérfanos y el aviso tras «Aplicar» protegido. Menores aplazados en TD-44.
- **Sitemap de producción sin chollos ni categorías** (previo a este trabajo): el Worker los leía con `supabaseAdmin` y el fallo se silenciaba. Ahora salen de la API (`GET /v1/deals/sitemap`, `/v1/categories`): en local 99 chollos (73 activos + 26 sin oferta) y 91 categorías, antes 0.
- Verificación: 653 pruebas backend unitarias, 56 de integración en un esquema tipo CI (Postgres 17 local) y las del catálogo sobre el esquema real, 450 de frontend, typecheck y lint sin errores; batería en vivo `local-env/qa` **164/164**; capturas a 375 y 1280 px sin desbordamiento; ejecución real de la revisión contra la Creators API sobre la copia local (156 productos en ~19 s; una segunda ejecución simultánea recibe 409).
- Deuda nueva: TD-39 a TD-44. **Para desplegar**: `pg_dump` previo, merge `develop`→`main`, rebuild en el NAS (la migración corre sola en `alembic upgrade head`); no hay dependencias nuevas.

## 2026-11-04 · Despliegue a producción

- Merge `develop`→`main` (`9772ddd`), copia de trabajo del share en `main`, rebuild en el NAS (`docker-compose build && up -d`: Pillow 13.0.0, `alembic upgrade head` sin cambios), web por Workers Builds en ~6 min, CI de `main` en verde. Comprobado: `/health` y `/health/ready` OK, `check-link` sin sesión → 401, `/publicar` 200, botón "Publicar chollo" en la home, JSON-LD de las fichas escapado. Backfill de `canonical_url`: 0 pendientes. Pendiente de confirmar: Redirect URL `https://buenchollotech.com/**` en Supabase Auth.
- Incidencia menor: el primer `git merge` falló con *Permission denied* porque el Vite del entorno local tenía abierto un directorio del share; se paró el entorno local y el segundo intento fue limpio. Lección en `docs/guides/LOCAL-ENV.md`: parar el entorno local antes de cambiar de rama o mergear en el share.

## 2026-11-04 · Entorno local de pruebas y prueba exhaustiva de `develop`

- Nuevo `local-env/` (guía `docs/guides/LOCAL-ENV.md`): `bct-local.cmd setup|start|stop|status|reset-db|logs|users|qa|stress`. Web + API + PostgreSQL 17 portable + capturador de correo en `localhost`, sin Docker y **aislado de la BD de producción**: esquema = `pg_dump --schema-only` del esquema real + `alembic upgrade head`; datos = copia de solo lectura del catálogo (tiendas, categorías, 157 chollos, blog, 152 programados). Auth, Storage y Amazon siguen siendo reales; scheduler y Telegram apagados. Reproducible en cualquier PC Windows (Python 3.11 + Node 20).
- Batería en vivo `local-env/qa` (pytest, 164 casos contra la API real local con 6 usuarios reales de prueba) y estrés `local-env/qa/stress.py` (8 escenarios).
- **Fallos encontrados y corregidos**: (1) **XSS almacenado** en las fichas públicas: el JSON-LD (`<script type="application/ld+json">`) se serializaba con `JSON.stringify` y un título o descripción con `</script>` rompía el bloque (afecta también a `main`; nuevo `src/lib/json-ld.ts` en chollo, inicio, categoría y blog); (2) un ASIN en minúsculas (`/dp/b09b8x9rgm`) no se reconocía: enlace **sin tag de afiliado**, sin autorrelleno y saltándose la detección de duplicados; (3) el admin podía guardar un chollo con cualquier `status` de texto libre (quedaba invisible); ahora `active|expired|scheduled|draft`; (4) `check-link` aceptaba IPs, `localhost`, hosts internos, credenciales en la URL y puertos raros como "tienda"; (5) test `test_preview_sin_candidatos_devuelve_lista_vacia` con un mock obsoleto que en local llamaba a Amazon de verdad.
- Deuda nueva: TD-36 (las migraciones SQL de `supabase/` no describen producción), TD-37 (clientes REST de Supabase que ignoran `DATABASE_URL`), TD-38 (menores).

## 2026-11-04 · Chollos de usuarios (cierre en `develop`)

- Los usuarios registrados pueden proponer chollos (`/publicar`, botón "+ Publicar chollo") y seguirlos en `/mis-chollos`; el admin los modera en `/admin/propuestas` (editar, aprobar como publicado/programado/borrador, rechazar con motivo). El autor recibe correo y notificación; el admin recibe aviso por correo (`ADMIN_NOTIFICATION_EMAIL`). La ficha pública muestra "Compartido por" y el cupón. Decisiones en ADR-015 (ingesta de imágenes) y ADR-016 (tabla separada, reescritores de afiliado, acortadores rechazados).
- Rango `a6feac7..HEAD` de `develop` (sin tocar `main`). Backend: módulos `submissions` y `affiliates`, `core/ssrf.py`, `core/body_limit.py`, rate limit por usuario, migración aditiva `20261103140000` (aplicada en la BD compartida; backfill de 178 chollos), dependencias `Pillow` y `limits`. Frontend: `features/submissions`, rutas `/publicar`, `/mis-chollos`, `/admin/propuestas`.
- Ronda final de correcciones tras la revisión de toda la rama: rate limit ya no falsificable con `X-Forwarded-For` (clave `CF-Connecting-IP`; por usuario en los endpoints de propuestas); conexión de BD liberada antes de E/S lenta; acortadores genéricos rechazados; aprobaciones programadas/borrador con texto propio; `asin` en `SubmissionResponse`; `AMAZON_AFFILIATE_TAG` obligatorio en producción; JWT con 30 s de margen de reloj; precios con separador de miles español.
- Verificación: 537 pruebas backend unitarias; 42 de integración en un Postgres 16 desechable (equivalente al job de CI; contra Supabase se salta el test que hace commit); 433 de frontend; typecheck, build y `pip-audit` limpios; lint sin errores. E2E Playwright de los dos specs nuevos: 16/16, dos veces seguidas. E2E real (2026-11-04) contra Supabase, Amazon y Zoho con usuarios de prueba creados y borrados después: check-link, subida/pegado/importación de imágenes, creación, duplicado 409, retirada, aprobar y rechazar con correos recibidos, navegador real sin respuestas distintas de 2xx; sin datos residuales. Estrés (`buenchollo-api/scripts/stress_submissions.py`, 5 usuarios): 50 check-link concurrentes → 20×200 y 30×429 sin 5xx; 20 creaciones del mismo producto → 1 pending, resto 409/429; 30 subidas de PNG sin 5xx y memoria estable (pico ~273 MB); ráfagas con `Retry-After`. Prueba de concurrencia local: 12 check-link con Amazon lento en 1,2 s (3,2 s sin liberar la conexión).
- Incidencias del proceso: un subagente ejecutó `taskkill /IM python.exe` (puede haber matado procesos Python locales; ya prohibido en las instrucciones); aprobar el chollo de la prueba real disparó 2 notificaciones de alerta a usuarios reales (se borraron con el chollo, ~11 min visibles).
- **Pendiente de despliegue** (checklist en `docs/project/08-deployment.md`): merge `develop`→`main`, `ADMIN_NOTIFICATION_EMAIL` y `AMAZON_AFFILIATE_TAG` no vacío en el `.env` del NAS, rebuild por `Pillow`/`limits`, Redirect URLs de Supabase Auth con `https://buenchollotech.com/**` y re-ejecutar `scripts/backfill_canonical_urls.py --apply`.
- Deuda nueva: TD-23 a TD-35 en `docs/project/10-technical-debt.md`.

## 2026-11-03 · Programación Telegram y web

- Telegram puede guardarse aunque falten datos para la web. El chollo enlazado queda en borrador y se marca `web_ready=false` hasta corregirlo desde Planificación.
- El título ya no exige tres caracteres: solo que no esté vacío. Planificación muestra un aviso visible para las fichas pendientes.
- El publicador envía Telegram sin activar la web incompleta. Con ASIN y precio mantiene la comprobación de stock y variación de precio; sin ellos conserva el texto aprobado por el administrador.
- El contexto Docker de API/scheduler excluye `.env`, entornos virtuales y cachés. Imagen reconstruida y comprobada sin `/app/.env`; la configuración de producción sigue entrando mediante `env_file` y el volumen montado.
- Merge funcional `cc9c827` y merge documental `3e6c1aa` en `main`. Migración `20261103120000_telegram_web_readiness.py` aplicada en producción y confirmada como head en el contenedor API. API y scheduler reconstruidos y reiniciados; API saludable y `/health` público responde 200. Los cinco trabajos de CI de ambos merges pasaron, incluida integración con PostgreSQL, E2E de Playwright y auditoría de seguridad. En local: 282 pruebas backend, 202 frontend con cobertura, TypeScript, ESLint y build SSR correctos. El E2E usa `PLAYWRIGHT_PORT` y sondeo de archivos en unidades de red.
- Comprobación web de producción (2026-11-03): portada y `/admin/chollos` responden 200; el HTML público carga `admin.chollos-6oze5U6N.js` y ese archivo contiene el nuevo aviso `WEB PENDIENTE`. El Worker actualizado está publicado. No se ha creado una programación real ni enviado contenido de prueba al canal Telegram; esa prueba funcional queda pendiente.

---

## 2026-11-01 · Sistema de correos Zoho y suite CI en verde

- **CI verde absoluto**: Run de GitHub Actions `41331100253` completado con éxito en los 5 jobs:
  - `Backend (pytest)`: 278 pruebas unitarias pasando en 19s (7 tareas en scheduler).
  - `Backend (integración + Postgres)`: 37 pruebas pasando en 43s.
  - `Security audit`: 0 vulnerabilidades en `pip-audit`, `npm audit` y `gitleaks`.
  - `Frontend (typecheck + lint + unit/integration)`: 187 pruebas Vitest con cobertura CORE ≥90%, ESLint y TypeScript sin errores.
  - `E2E (Playwright)`: 17 pruebas E2E pasando en 39s sobre Chromium.
  - Total: **519 pruebas automatizadas**.
- **Estabilidad de testing**:
  - Resuelto edge-case en `scheduled-deal-edit.spec.ts` (desbordamiento de semana/mes en FullCalendar en domingos) mediante `page.clock.setFixedTime`.
  - Cobertura total de `translateAuthError` en `src/lib/errors.test.ts` (100% branches/lines).
  - Mocks defensivos en `WelcomeProfileDialog.test.tsx` (`sendWelcomeEmail`).
- **Ruta dedicada de restablecimiento**: Creada `/restablecer-password` con formulario aislado
  (nueva clave + confirmación) y listener global ante eventos `PASSWORD_RECOVERY` de Supabase Auth.
- **Flujo de confirmación de email**: `Confirm email` configurado en Supabase Auth (`User Signups`);
  los registros con contraseña requieren verificación previa vía correo, retornando a `/login?confirmed=1`
  con confirmación explícita, mientras que los accesos con Google OAuth entran de inmediato.
- **Localización de errores Supabase**: `translateAuthError` traduce a español amigable todos los
  mensajes de error de autenticación (rate limit con contador de segundos, credenciales, caducidad OTP).
- **Correos transaccionales**: Integración completa de Zoho Mail (`smtp.zoho.eu:465` SSL)
  con `info@buenchollotech.com` como remitente oficial y `contacto@buenchollotech.com`
  como dirección de respuesta.
- **Flujos de negocio**:
  - Correo oficial de bienvenida al registrarse / completar el perfil (`POST /v1/auth/welcome`),
    con control de idempotencia vía `welcome_email_sent_at` en metadatos de Supabase Auth.
  - Resumen nocturno de alertas a las 21:00 en el scheduler para usuarios con aviso activo,
    cumpliendo con cabecera `List-Unsubscribe` y disclaimer de Amazon Afiliados.

## 2026-10-27 · Limpieza de advisories de dependencias y cabeceras web

- `zod` 3.25.76 → ^4.6.7 (GHSA-mrhx-c7xc-m3w5); único cambio de código:
  `z.ZodIssueCode.custom` → `"custom"` en `lib/validation/`.
- Overrides temporales en `buenchollo-web/package.json`: `miniflare.undici`
  = 7.30.1 y `@tailwindcss/typography.postcss-selector-parser` = 6.1.5
  (retirada condicionada, ver TD-22 en `docs/project/10-technical-debt.md`).
- `vitest`/`@vitest/coverage-v8` ^4.1.12, PyJWT 2.15.1, parches TanStack Start
  y Tiptap. `npm audit` (incl. dev) y `pip-audit` → 0; umbral CI de
  `npm audit` pasa de `critical` a `high`.
- Cabeceras de seguridad en las respuestas SSR del Worker (`src/start.ts`),
  cubiertas por `e2e/security-headers.spec.ts`.
- PR #62 mergeado a `main` (`90764cf`): CI completo y Workers Builds en verde;
  cabeceras comprobadas con `curl -sI https://buenchollotech.com`.

---

## Histórico resumido (hasta 2026-09)

La bitácora detallada anterior a octubre de 2026 se retiró de este fichero; sigue en el historial de Git (`git log -p -- PROJECT_STATUS.md`). Una línea por hito, con la fecha de cierre. Las cifras de pruebas de esas fechas están superadas: las vigentes están en [`docs/project/06-testing-and-quality.md`](docs/project/06-testing-and-quality.md).

**Arquitectura y calidad**
- 2026-05-26 · Refactor de buenas prácticas previo a v1.0.0 (SOLID/DRY/KISS): errores internos sanitizados, `DealService`, favoritos y estadísticas solo por API. ADR-002 cumplido al 100 %.
- 2026-05-27 · Hardening de seguridad: RLS activado en las 12 tablas tras el aviso crítico `rls_disabled_in_public` de Supabase ([ADR-006](docs/adr/ADR-006-rls-service-role.md)); ADR-003 a ADR-007.
- 2026-05-30 · Hardening arquitectónico F1–F7 (30 tareas) y release v1.0.0: `request_id`, logging estructurado, rate limiting, audit log, health checks, API `/v1`, frontend por features con TanStack Query y CI/CD.
- 2026-05-30 · Módulo de calidad: Vitest + Testing Library y estrategia 100/80/0 ([ADR-008](docs/adr/ADR-008-estrategia-calidad-testing.md)).
- 2026-06-02 · Módulo de seguridad: auditoría OWASP Top 10 con 6 hallazgos medios resueltos (SEC-01 a SEC-10, resumidos en [`07-security.md`](docs/project/07-security.md)); uso supervisado de IA ([ADR-009](docs/adr/ADR-009-uso-de-ia-en-desarrollo.md)).
- 2026-07-16 · Estabilización tras la auditoría técnica de julio; validación local de JWT con JWKS ([ADR-010](docs/adr/ADR-010-validacion-jwt-local.md)).
- 2026-07-17/18 · Cierre de la deuda técnica de la auditoría: `__init__.py` en todos los módulos, Dockerfile con usuario no root, scheduler en contenedor dedicado con `--workers 2` en la API, pool SQLAlchemy acotado y regla de caché de Cloudflare (la primera versión se retiró el mismo día por servir contadores obsoletos; detalle en [`Cloudflare.md`](docs/guides/Cloudflare.md)).
- 2026-07-22 · Blog con editor Tiptap ([ADR-011](docs/adr/ADR-011-blog-tiptap-editor.md)).

**Funcionalidad**
- 2026-08-09 · Notificaciones in-app en popover y alertas recomendadas.
- 2026-08-10 · Motor genérico de tareas programadas con la revisión de precios de Amazon como primera tarea ([ADR-012](docs/adr/ADR-012-motor-tareas-programadas.md)).
- 2026-08-12 · Motor de IA unificado con OmniRoute y fallback de modelos gratuitos ([ADR-013](docs/adr/ADR-013-motor-ia-unificado-omniroute-modelos-gratuitos.md)); 2026-08-29: failover a OpenAI oficial ante respuestas vacías o caídas.
- 2026-08-29 · Sugerencia de etiquetas de Telegram: comparación sin distinguir mayúsculas y blindaje en tres capas (timeout rápido con fallback a OpenAI, heurística de sinónimos en backend y coincidencias locales en el cliente).
- 2026-08-30 · Selector de motor de IA (OmniRoute / OpenAI / Auto) en el autocompletado de Amazon; la revisión de precios conserva el chollo si Amazon omite los campos de descuento pero el precio sigue en rango.
- 2026-09-05 · Recorte persistente de imágenes para Telegram (subida al bucket `deal-images`, migración idempotente que lo crea).
- 2026-09-25 · Fotos a Telegram como `multipart` (descarga previa) para evitar «failed to get HTTP URL content»; categoría de rescate «Varios» si la IA no clasifica.
- 2026-09-26 · Analítica first-party con atribución por sesión ([ADR-014](docs/adr/ADR-014-analitica-first-party-atribucion-sesiones.md)), enlaces `link.amazon`, ruta `/telegram` y edición integral de publicaciones programadas.

**Rendimiento (completado)**
- 2026-07-18 · Fase 1 (TD-11): API con 2 workers y `buenchollo-scheduler` aparte, pool de conexiones acotado a 10 como máximo contra el pooler de Supabase y caché de borde para GET públicos.
- 2026-08-29 · Fase 2: índice GIN trigram `ix_deals_title_trgm` (migración `20260829140000`) para las búsquedas `ILIKE`; `TelegramPanel` cargado con `React.lazy`; `GZipMiddleware(minimum_size=500)` (reduce un 70–80 % el tráfico de los listados grandes).

**Incidentes y lecciones**
- 2026-08-10 · 126 artículos de blog de prueba llegaron a producción porque `pytest -m integration` se ejecutó contra la base real y dos suites no limpiaban sus datos. Se restauró el estado correcto y se añadieron fixtures de limpieza por ID (TD-15, cerrado el 2026-08-29). Los tests de integración nunca deben apuntar a la base de producción.
- 2026-08-15 · El `.env` del NAS tenía `APP_ENV=local`: la API aceptaba CORS desde `localhost` y no enviaba HSTS. Se corrigió a `production`; tras tocar el `.env`, comprobar que `/health` devuelve `"environment":"production"`.
- 2026-09-02 · `scheduled_deals` se creó sin RLS (aviso crítico de Supabase). Se activó y se añadió `test_migrations_rls.py`, que falla si una migración crea una tabla pública sin RLS. 2026-09-05: hardening del Advisor (política `user_roles` con `(select auth.uid())`, `REVOKE EXECUTE` en funciones `SECURITY DEFINER`, `pg_trgm` movida al esquema `extensions`).
- 2026-09-02 · La revisión automática de precios fallaba en silencio por un `NameError` tras un refactor (el botón manual sí funcionaba). Corregido; ahora los fallos de cableado del worker deben llegar a la observabilidad (TD-19, cerrado el 2026-11-07).
