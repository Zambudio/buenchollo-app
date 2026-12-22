# Publicador automático del blog (Drive → blog)

Convierte los artículos que se dejan en Google Drive en posts del blog con la misma plantilla que los publicados a
mano (artículo de referencia: «Mejores gafas de realidad virtual de 2026 para jugar»), y los programa a las 21:00
(hora de Madrid). Decisión: [ADR-027](../adr/ADR-027-publicador-automatico-blog.md). Código:
`buenchollo-api/app/modules/blog_autopublish/`.

## Qué hace

Job `blog_autopublisher` del contenedor `buenchollo-scheduler`, cada hora en el minuto 40:

1. **Mueve a «Publicados»** las carpetas cuyo post ya está publicado (lo publicara el job o tú a mano). Cada movimiento
   se reserva antes (`moving` en `blog_drive_imports`): con dos pasadas a la vez solo una mueve la carpeta, si
   falla vuelve a su estado para reintentarlo, y una carpeta que ya estaba en «Publicados» cuenta como movida.
2. Si son más de las 20:45 o hoy ya hay un artículo programado, termina.
3. **Calendario**: cuenta las carpetas pendientes de «Sin publicar» aún sin procesar. Con 7 o más, publica cada día;
   con menos, las reparte en lo que queda de semana dando prioridad al fin de semana (con 3: viernes, sábado y
   domingo). Se recalcula cada día con lo que haya.
4. Si hoy toca, toma la carpeta **más antigua**. Crea el post en borrador y, si está completo, lo **programa para
   hoy a las 21:00** con la programación nativa del blog. Si se queda en borrador, prueba con la siguiente (máximo 3
   por pasada).

Cada carpeta procesada queda en la tabla `blog_drive_imports`, con su post y su estado. Una carpeta nunca se publica dos
veces, aunque no se haya podido mover. Un post en borrador o con error avisa al canal Admin de Telegram con lo que falta.

### Cómo se monta un artículo

- **Markdown**: el `[ChatGPT] - ….md` o el `articulo.md` (formato Claude) de la carpeta; los `notas*.md` se ignoran.
  Lee la ficha de metadatos (título y descripción SEO, slug, extracto, categoría, tags, alt de portada, destacado),
  el `# Título`, las secciones `##` → H3 y cada producto `###` con «Ventajas» → H4. No publica las líneas de
  «Comprobar precio», los marcadores de afiliado, el aviso de afiliados (la web ya lo pone) ni nada desde
  «## Recursos gráficos». La conclusión pasa a «Conclusión: veredicto BuenChollo Tech». Sus párrafos van en el
  recuadro «Veredicto» (`callout`, solo párrafos: una lista o tabla de la conclusión va detrás). Las listas y tablas
  del Markdown salen como listas y tablas del editor (las listas sangradas, anidadas; las filas de una tabla
  se igualan a la más ancha sin perder celdas), y las «Ventajas» y «A tener en cuenta» de cada producto, como
  listas. Tras la intro se añade «Resumen rápido: nuestra selección», una tabla «Modelo / Por qué elegirlo» con los
  productos que tienen ficha (si son al menos 2). El título SEO se guarda sin «| BuenChollo» al final: la web ya lo
  añade.
- **Productos**: búsqueda en Amazon (Creators API). Solo se acepta un anuncio cuyo título nombra la marca y el código
  de modelo, sin packs ni recambios, preferiblemente con stock. Si hay duda, decide la IA. Foto: la de Amazon, sin
  fondo (abajo, «Foto sin fondo»), centrada en un lienzo WebP transparente de 600 × 600, igual para todas. Bajo la foto, la ficha «Producto manual» con el enlace
  largo `https://www.amazon.es/dp/<ASIN>?tag=<tag>` y el botón «Ver en Amazon».
- **Libros y contenidos**: la búsqueda descarta lo que Amazon clasifica como libro, audiolibro, música, película, software o
  tarjeta regalo («DWARF 3 GUÍA DE USUARIO» es un libro, no el telescopio). Vale también para los sustitutos.
- **Accesorios**: un título que solo nombra el modelo en «compatible con …» o detrás de «para <marca>» es de otro producto
  (una fuente «Compatible con WORX M700» no es el robot) y se descarta antes de elegir.
  Si hay palabras entre «para» y la marca («Funda para ratón Razer …»), no cuenta como coincidencia exacta: decide la IA.
  Tampoco si el título trae una palabra de accesorio que el modelo buscado no tiene («Funda protectora Razer …»).
  Los sustitutos tienen que decir qué son fuera de «para …» y «compatible con …» (un aceite «compatible con destructora de
  papel» no vale). En los artículos sobre fundas, soportes o cargadores esas palabras son el propio tema y no se descartan.
- **Producto que no está en Amazon.es**: se busca un **sustituto** del mismo tipo y papel en la comparativa. La IA
  reescribe su sección (H4, análisis, ventajas y «a tener en cuenta») solo con datos de su ficha, y ajusta sus
  menciones en el resto del texto. Solo se le ofrecen a la IA candidatos del
  **mismo tipo** según Amazon (`domain/product_type.py`): al buscar el tema del artículo se ve qué categoría domina
  en los resultados y qué palabras comparten sus títulos, y el candidato tiene que cumplir ambas. La categoría es **una sola**:
  la tienen al menos el 60 % de los resultados y ninguna otra reúne, entre los demás, más de la mitad que ella. Así un medidor de CO₂ no sustituye a una
  estación meteorológica aunque su título lo diga. Si el tipo no queda claro (dos categorías
  mezcladas, como en «robots limpiacristales», o un nombre que Amazon.es no usa, como «gimbals»), no hay sustituto: medido el
  2026-12-22 con las 70 carpetas legibles de «Sin publicar», pasa en 12. Si no hay sustituto, se quita el producto y sus menciones. Una tabla del Markdown que
  nombra un producto quitado o sustituido se quita entera (la IA no reescribe celdas). Con menos de 2
  productos válidos, el artículo se queda en borrador y **no se quita nada**: el texto de los productos que faltan se conserva,
  sin ficha de compra, para que lo arregle una persona. El registro y el aviso dicen cuáles faltan y cuántos válidos hay.
  Ese borrador no sale solo: ni el job, ni otra pasada, ni `import --schedule` lo programan; hay que hacerlo en el panel. Todo queda anotado en `notes` del registro.
- **Comprobación de datos** (no hay revisión humana): tras reescribir, la sección se parte en afirmaciones (cada
  frase de los párrafos y cada ventaja o contra) y la IA juzga dos veces, por separado, si cada una consta
  en la ficha; solo se queda lo que respaldan los dos juicios (sin respuesta, el sustituto se descarta). Después, un
  filtro determinista (`domain/grounding.py`) quita toda frase o punto con una cifra que no aparece en la ficha
  (p. ej. «4 × 12 mm» si la ficha dice 4 × 40, «35 horas de batería», «USB-C 3.2») y toda frase que hable de
  «la ficha» o de lo que «no se especifica». Lo mismo vale para las menciones reescritas en el resto del
  artículo. Si la sección se queda sin análisis o sin ventajas, el sustituto se descarta.
- **Portada** (regla del dueño, 2026-12-07): todas las portadas son **fotos realistas** con la estética del blog
  (escena oscura, luz azul/cian, productos sobre escritorio o escena coherente, 16:9). Nunca una ilustración:
  - Los `*portada*.svg` se ignoran (ni se descargan). Entre los `*portada*` PNG, JPG o WebP, la IA elige la foto que
    mejor representa el tema; si ve que todas son ilustraciones, las descarta.
  - Sin ninguna foto (p. ej. las carpetas «Claude - …», que solo traen SVG), se **genera** una con la API de imágenes
    de OpenAI (`BLOG_AUTOPUBLISH_COVER_MODEL`, por defecto `gpt-image-2.5-flare`, el más barato de la cuenta:
    `gpt-image-1-mini` no está disponible en ella). La IA de texto describe la escena y escribe el **alt** de esa
    foto, que sustituye al del Markdown. La imagen se pide a 1536 × 1024 con dos portadas publicadas como
    referencia de estilo (`app/assets/images/blog_cover_refs/`, endpoint de edición) y se recorta a 16:9.
    **Coste**: unos 0,02-0,03 USD por portada en calidad `medium`, solo en los artículos sin foto.
  - Si OpenAI rechaza esa portada concreta, el artículo se queda **en borrador** sin portada y llega el aviso al canal Admin con el
    motivo (paso que falló, tipo de error y mensaje recortado; nunca la traza ni la clave).
  - Ese borrador **no se reintenta solo**: la carpeta queda registrada (`needs_review`) y las pasadas siguientes la
    saltan, así que no se generan más imágenes por ella. Se arregla subiendo una portada en el panel y programando el
    post, o borrando el post y su fila de `blog_drive_imports` para que la próxima pasada lo importe de nuevo (una
    generación más). Lo hace `requeue` (abajo), con copia previa.
  - La portada se sube en WebP (máx. 1600 px de ancho) a `blog-images/autopublish/<slug>/`.
- **Categoría**: la del Markdown si existe; si no, la IA elige la más parecida (y lo anota).
- **IA**: el modelo de texto más barato de OpenAI (`gpt-6-luna`: 0,10 USD de entrada y 0,50 USD de salida por millón de
  tokens, comprobado el 2026-12-22) para todo, por decisión del dueño. Hasta el 2026-12-11 era `gpt-5-nano`, que OpenAI apagó. La descripción del PR del publicador explica la
  calidad de la reescritura de sustitutos con nano, con ejemplos.

### Foto sin fondo

Código: `infrastructure/cutout.py`. El modelo (`isnet-general-use`) a veces da por fondo partes del producto: la carcasa blanca del
QNAP TS-233, pero también el cristal negro de una báscula o una tablet. Como las fotos principales de Amazon llevan fondo liso, lo que
quita se compara con el color del fondo:

1. **Recorte normal**: se piden las máscaras de isnet y de `u2net`. Si no falta nada, sale el recorte de isnet con el mismo contorno y
   el interior opaco (un 90 % de opacidad se veía como una mancha oscura).
2. **Recorte rehecho**: si falta más del 1,5 % del producto o hay manchas, se añade una pasada de isnet con los blancos oscurecidos.
   Si a u2net no le falta nada, se usa su contorno. Si no, se juntan las tres máscaras con las piezas que no son del color del fondo.
   Una sombra nace del color del fondo y crece hacia el producto, y así se distingue de una carcasa blanca, que empieza con un
   escalón. Los huecos (un anillo) siguen vacíos y se quitan las tiras finas de suelo casi blanco.
3. **Foto original en tarjeta clara**: sale la foto entera sobre una tarjeta blanca de esquinas redondeadas si:
   - la foto no tiene fondo liso;
   - hay una zona grande que puede ser sombra o carcasa y no se puede saber;
   - **el borde saldría a escalones**: más del 2 % del contorno casi no se distingue del fondo y ningún modelo lo ve en la foto
     normal. Ahí el borde lo dibujan los bloques del JPEG. Es el caso del QNAP TS-233.

Lo que cruza la foto de lado a lado cuando el producto no llega a los lados (el borde de un monitor bajo una webcam) es el soporte, no
producto: si solo falta eso, el recorte normal se queda como está.

Solo se decide qué píxeles se ven; nunca se pinta producto. El log dice cómo salió cada foto. Con las 74 fotos del publicador que tenían
original en Amazon el 2026-12-22, que son las que sirvieron para ajustar los umbrales: 50 salen con el recorte normal, 21 rehechas y 3 en
tarjeta (QNAP TS-233, Deco BE65 y proyector Thunrlge; ninguna salía bien antes).
Validado después, sin reajustar nada, con otras 40 fotos de productos de la cola: 27 con el recorte normal, 8 rehechas y 5 en
tarjeta. Ninguna pierde producto que hoy se vea; una sale algo peor (Fanttik E1 Max) y otra sigue sin su conector (RØDE Wireless Micro).

### Si la IA se cae

«La IA no funciona» y «el producto no se confirma» son cosas distintas:

- **Caída general** (modelo retirado, clave, cuota, OpenAI caído tras 2 reintentos, parámetros que el modelo no admite):
  la pasada se para, la carpeta **sigue en la cola** y no se crea ningún borrador. Llega **un** aviso al canal Admin con el
  motivo real (`gpt-5-nano: HTTP 404 model_not_found …`) y, si sigue caída, un recordatorio cada 24 h. La hora del último
  aviso se guarda en `blog_drive_imports` (fila `aviso-ia-caida`, estado `error`; no es una carpeta: ni `status`, ni los
  pendientes, ni `requeue` la tienen en cuenta), así que reiniciar el
  scheduler o lanzar `run-job` a la vez no lo repite; se borra cuando un artículo se monta bien. El job lo
  reintenta cada hora y sigue solo cuando la IA vuelve. Código: `infrastructure/openai_chat.py` y `AIUnavailableError`.
- **Problema de un artículo** (respuesta ilegible, contenido rechazado): solo ese artículo se queda en borrador.

Modelo retirado: mira el sustituto y el precio en la [lista de OpenAI](https://developers.openai.com/api/docs/deprecations),
cambia `BLOG_AUTOPUBLISH_AI_MODEL` y `BLOG_AUTOPUBLISH_WRITER_MODEL` (o `BLOG_AUTOPUBLISH_COVER_MODEL`) en el `.env` del
NAS y recrea el scheduler (`up -d --no-deps --force-recreate buenchollo-scheduler`; un `restart` no relee el `.env`).
El modelo tiene que admitir `reasoning_effort` y, para elegir portada, imágenes.

## Configuración

Variables en el `.env` del NAS (ver [`04-configuration.md`](../project/04-configuration.md)):

| Variable | Valor |
|---|---|
| `BLOG_AUTOPUBLISH_ENABLED` | `true` para activar el job |
| `BLOG_AUTOPUBLISH_AUTHOR_ID` | UUID del perfil que firma (un admin) |
| `BLOG_AUTOPUBLISH_AI_MODEL` / `BLOG_AUTOPUBLISH_WRITER_MODEL` | `gpt-6-luna` (usa `OPENAI_API_KEY`) |
| `BLOG_AUTOPUBLISH_COVER_MODEL` / `BLOG_AUTOPUBLISH_COVER_QUALITY` | `gpt-image-2.5-flare` / `medium` (portada generada si no hay foto) |
| `REMBG_URL` | `http://buenchollo-rembg:7000` |
| `GOOGLE_DRIVE_CLIENT_ID` / `GOOGLE_DRIVE_CLIENT_SECRET` / `GOOGLE_DRIVE_REFRESH_TOKEN` | OAuth de Drive (abajo) |
| `BLOG_DRIVE_PENDING_FOLDER_ID` / `BLOG_DRIVE_PUBLISHED_FOLDER_ID` | Carpetas «Sin publicar» y «Publicados» |

También necesita las credenciales de Amazon y de Supabase Storage que ya usa la API (bucket `blog-images`, ruta
`autopublish/<slug>/`).

### Autorizar Google Drive (una vez)

Guía paso a paso para el dueño: [`BLOG-DRIVE-OAUTH.md`](BLOG-DRIVE-OAUTH.md). En resumen: cliente OAuth **App de
escritorio** con la pantalla de consentimiento **en producción** (en «prueba» el token caduca a los 7 días) y
`python scripts/blog_autopublish.py authorize-drive --client-file <json> --write-env <.env del NAS>`. Las tres
credenciales se guardan directamente en el `.env` sin mostrarse.

El permiso es `drive` completo, porque hay que leer las carpetas y moverlas entre «Sin publicar» y «Publicados».

## Despliegue

- `docker-compose.yml` añade `buenchollo-rembg` (imagen `danielgatis/rembg:2.0.88`, amd64, sin puerto publicado). La
  primera petición de cada modelo lo descarga (isnet y u2net, ~175 MB cada uno) al volumen `rembg-models`; `U2NET_HOME` es lo que hace que
  vayan ahí. Tarda unos 2 minutos en escuchar tras arrancar. En el NAS, isnet tarda 8-10 s por pasada; cada foto lleva 2 pasadas, o 3 si
  hay que rehacerla (20-40 s estimados, sin medir allí u2net ni el cambio de modelo). `--max-sessions 1` deja un solo modelo en memoria:
  medido en un PC, el pico sube unos 300 MB sobre un modelo solo, frente a 2,3 GB sin el límite.
  La 2.0.89 devuelve 500 en cada petición (FastAPI 0.165.1 con
  OpenTelemetry 1.46.0): antes de subir el tag, pruébalo con un contenedor temporal en la red del compose.
- Migración `20261207120000` (tabla `blog_drive_imports`); se aplica sola al arrancar `buenchollo-api`.
- Orden: rebuild de `buenchollo-api` y `buenchollo-scheduler`, `up -d buenchollo-rembg`, variables en el `.env`, y
  `BLOG_AUTOPUBLISH_ENABLED=true` al final.

## Uso manual (CLI)

Desde `buenchollo-api/`, con el `.env` cargado:

| Comando | Qué hace |
|---|---|
| `python scripts/blog_autopublish.py build --folder <carpeta local> --out <dir>` | Ensayo: monta el artículo sin tocar la BD (imágenes a disco) y escribe `post.json` |
| `… import --drive-folder-id <id> [--schedule 2026-12-12T21:00]` | Importa una carpeta de Drive: borrador o, con `--schedule` y completo, programado |
| `… import --folder <carpeta local> [--schedule …]` | Igual desde una carpeta local (no queda en `blog_drive_imports`) |
| `… run-job` | Una pasada del job ahora |
| `… requeue --drive-folder-id <id> [<id> …] --backup-dir backups/<nombre>` | Devuelve a la cola borradores **sin editar** (ver abajo). `--dry-run` solo dice qué haría |
| `… restore --backup <copia>.json [<copia> …]` | Deshace un `requeue` a partir de sus copias |
| `… recut --dir backups/<nombre> [--dry-run \| --undo]` | Rehace recortes malos de artículos publicados y programados (ver abajo) |
| `… status` | Últimos registros de `blog_drive_imports` |

### Devolver borradores a la cola (`requeue` / `restore`)

`requeue` borra el post y su registro, y el job vuelve a importar la carpeta a su ritmo de un artículo al día.

- **Copia antes de borrar**: `<id del registro>_<id del post>.json`, con hash SHA-256. Se escribe aparte, se relee y solo
  entonces toma su nombre. Si el proceso se corta antes de confirmar, la base de datos no cambia: repite el comando y
  aprovecha la copia. Una copia distinta o dañada para ese elemento.
- **Solo borradores que se puede demostrar que nadie ha editado**: el publicador guarda el post y su registro en la misma
  transacción, y PostgreSQL anota en cada fila la última que la escribió (`xmin`). Si no coinciden, alguien tocó el post
  después, aunque fuera al instante. Además `created_at` y `updated_at` tienen que coincidir. No hace falta ningún
  marcador, así que sirve para borradores antiguos. Una excepción: tras restaurar la base de
  datos entera desde un `pg_dump`, el `xmin` es el de la restauración y ya no prueba nada; ahí no uses `requeue`.
- **Uno a uno**: si uno falla, sigue con el resto y el comando acaba con código 1.
- `restore` comprueba la copia y vuelve a crear las dos filas con sus ids y fechas. No pisa nada: si la carpeta ya se ha
  vuelto a importar, lo dice y no la toca.

### Rehacer recortes ya publicados (`recut`)

Solo toca las fotos que subió el publicador; las puestas a mano se dejan. Desde `buenchollo-scheduler`, fuera de las 20:45-21:15 y de
las pasadas del publicador (minuto 40), porque ocupa rembg durante un buen rato:

1. `recut --dir backups/recut-<fecha> --dry-run [--slug <slug> …] [--include <ASIN> …]`: baja cada foto de Amazon, la recorta y deja
   `original`, `actual.webp` y `nuevo.webp` de las que cambian, más `plan.json`. No escribe en la web. `--include` rehace también fotos
   cuyo contorno está bien (para quitar manchas).
2. **Mira las fotos** de la carpeta.
3. `recut --dir backups/recut-<fecha> [--skip <ASIN> …]`: publica justo lo revisado. Cada artículo es una transacción, con copia de su
   contenido en `copias/`; la foto nueva lleva otro nombre (las URL tienen un año de caché) y la anterior no se borra. La fecha de
   actualización del artículo no cambia. Se puede repetir.
4. `recut --dir backups/recut-<fecha> --undo`: vuelve a las fotos anteriores y respeta lo que se haya editado entre medias.

Para los artículos del 2026-12-22: `--include B09BTTVJLX B0991GVBYK` (BenQ GS50 y Ecowitt, con manchas).

## Problemas conocidos

- En un recorte normal con el borde a medio borrar, hacer opaco el interior puede marcar una línea o una muesca (Fanttik E1 Max).
- El recorte rehecho puede dejar algún diente pequeño en el borde, y un accesorio de la foto que antes faltaba hace el producto más pequeño. Un detalle por debajo del 1,5 % del producto (un cable fino) se puede perder sin aviso.

- Los motivos de los H4 los escribe la IA cuando el Markdown no los trae («Nombre: motivo»).
- Algunas fotos de Amazon son pequeñas (≈260 px); salen nítidas pero no grandes.
- Un post en borrador (`needs_review`) no se reintenta: corrígelo en el admin y publícalo o prográmalo; la siguiente
  pasada mueve la carpeta.
