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
   por pasada). Si una carpeta falla por algo suyo, sigue en la cola y se prueba la siguiente.

Cada carpeta procesada queda en la tabla `blog_drive_imports`, con su post y su estado. Una carpeta nunca se publica dos
veces, aunque no se haya podido mover. Un post en borrador, una carpeta con error o una
duplicada avisan al canal Admin de Telegram con el motivo. **Duplicada**: ya existe un artículo con ese slug. No se importa ni se mueve sola a
«Publicados». Si es un artículo nuevo, cámbiale el slug y súbelo en otra carpeta; si no, muévela tú.

Mientras se importa, la carpeta queda reservada (`in_progress`). La reserva se renueva cada 5 minutos y caduca a los 30 sin señal, así que si el
scheduler se reinicia a media importación, una pasada posterior la recupera. No lo reinicies entre las 20:40 y el final de esa pasada: ya no hay
otra a tiempo para ese día.

### Cómo se monta un artículo

- **Markdown**: el `[ChatGPT] - ….md` o el `articulo.md` (formato Claude) de la carpeta; los `notas*.md` se ignoran.
  Lee la ficha de metadatos (título y descripción SEO, slug, extracto, categoría, tags, alt de portada),
  el `# Título`, las secciones `##` → H3 y cada producto `###` con «Ventajas» → H4. No publica las líneas de
  «Comprobar precio», los marcadores de afiliado, el aviso de afiliados (la web ya lo pone) ni nada desde
  «## Recursos gráficos». La conclusión pasa a «Conclusión: veredicto BuenChollo Tech». Sus párrafos van en el
  recuadro «Veredicto» (`callout`, solo párrafos: una lista o tabla de la conclusión va detrás). Las listas y tablas
  del Markdown salen como listas y tablas del editor (las listas sangradas, anidadas; las filas de una tabla
  se igualan a la más ancha sin perder celdas), y las «Ventajas» y «A tener en cuenta» de cada producto, como
  listas. Tras la intro se añade «Resumen rápido: nuestra selección», una tabla «Modelo / Por qué elegirlo» con los
  productos que tienen ficha (si son al menos 2). El título SEO se guarda sin «| BuenChollo» al final: la web ya lo
  añade.
- **Destacado**: nunca se marca, aunque la ficha diga «Artículo destacado: Sí». El carrusel de la portada del blog se elige a mano
  en el panel ([`BLOG-CARRUSEL.md`](BLOG-CARRUSEL.md)).
- **Nombre y motivo de cada producto**: salen del título `### Nombre: motivo`. Un paréntesis final que opina
  («LG 27GR95QE-B (el salto a OLED)», «(gama alta)») es el motivo y no se usa al buscar en Amazon. El que identifica el modelo
  («(Gen 2)», «(2 TB)», «(49")», «(sin Ray-Ban)») se queda en el nombre, y también si delante solo queda la marca
  o si sin él dos productos del artículo se llamarían igual («Xbox Series (la digital)» y «Xbox Series (la de disco)»). Para que cuente como
  opinión tiene que empezar por un artículo, «para», «ideal» o «gama» y no llevar cifras ni palabras como «versión» o «modelo»; ante la
  duda, se queda. El motivo empieza en minúscula, pero las siglas conocidas (QHD, OLED, IPS, USB-C…) salen siempre en mayúsculas en el título
  y en la tabla (`tidy_reason`, en `domain/article.py`; ahí se añade la que falte).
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
  menciones en el resto del texto. La IA recibe también el modelo que da Amazon, y el nombre tiene que distinguir el producto enlazado de
  otros de la marca: «HP OMEN 27q» (165 Hz) no es el «OMEN 27q G3» (240 Hz). Si al nombre le falta la generación («G3», «Gen 2») o la
  variante («Pro») de ese modelo, se añade en todas las menciones del artículo (`complete_model`, `use_full_name`). Una cifra suelta va siempre
  con su palabra («SUPERLIGHT 2», nunca «PRO X 2»), y el nombre no se corta por medio del modelo (tope: 8 palabras). No se añaden las medidas («1 TB», «45 W»; «8a» o «5M» pegados sí, son modelos), las referencias
  internas («90LM0C80-B01171»), la región («(EU)») ni la revisión del aparato («V1»; «v2» solo si también sale en el título). La mención sin
  marca («el OMEN 27q») se completa solo si lleva un código que ningún otro producto del artículo comparte.
  Si trae un código que no está en el título ni en el modelo, el sustituto se descarta; el guion y el espacio dan igual («WH-1000XM5» y
  «WH1000XM5», «Gen 2» y «Gen2»). Cuando Amazon no da el modelo o solo da una
  referencia interna, manda el título. Solo se le ofrecen a la IA candidatos del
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
- **Portada** (decisión del dueño, 2027-01-02; anula las fotos realistas del 2026-12-07): **siempre se genera**, y todas son de la misma colección:
  **un solo producto en dibujo de cómic sobre el azul de la marca**. Las imágenes `*portada*` de la carpeta no se usan ni se descargan.
  Estilo y textos: `domain/cover_style.py`; llamadas: `infrastructure/openai_cover_generator.py`; fondo: `infrastructure/cover_canvas.py`.
  - **Paleta**: fondo `#1E66DC` donde da la luz y `#0E3F98` en los bordes (el azul de las letras del logo), sombra `#0A2C70`. El producto, en blanco y
    grafito con detalles en cian y uno pequeño en ámbar, aunque el real sea de otro color: así combinan todas y ninguno se pierde en el azul.
  - **El fondo no lo pinta la IA**: entrega el producto en PNG sin fondo y `cover_canvas.py` lo limpia (quita velos y resplandores), lo escala por superficie, lo centra y le pone el
    azul, la luz y la sombra, iguales en todas. Si la imagen no viene recortada o trae el producto cortado
    por el borde, cuenta como fallida y se repite; si lo mete en un recuadro, la rechaza la revisión.
  - **Tres variantes** por artículo: `frontal`, `angulo` (de tres cuartos) y `uso` (con la pieza suya que mejor explica para qué sirve). La IA
    de texto mira las fotos de los productos y escribe las tres escenas con su alt; la de imagen las pinta solo con ese texto: con las fotos copiaba los logotipos.
    Nunca llevan personas. Las publicadas con estilos anteriores son `contexto`, `detalle` y `persona`, y se siguen reconociendo.
  - **Cuál se publica**: la IA las revisa (estilo, textos o logotipos, producto reconocible y entero, manos), rechaza las que llevan algo más que el producto, otros colores
    o un contorno sucio, y elige la que mejor explica el artículo; a igualdad, de tipo distinto al de las dos últimas portadas. Las otras se suben también y su dirección queda en `notes` de `blog_drive_imports`, con el motivo si las rechazó.
    Puede haber menos de tres si OpenAI se niega a pintar alguna. Una respuesta que no es la pedida o se contradice (elige una que ella misma
    rechaza) no vale: se le pregunta otra vez, sin repintar.
  - **Reintento**: lo que OpenAI rechaza se repite una vez, solo esa variante; si ninguna pasa la revisión, se repiten las tres.
  - **Lo pagado no se paga dos veces**: escenas, imágenes y revisión se guardan al momento en `backups/portadas-publicador/<carpeta>/<slug>/`. Si
    después falla Storage, la revisión o la base de datos, la siguiente pasada sigue desde ahí. El tope es de **dos imágenes por variante (seis por
    artículo) entre todas las pasadas**; al agotarse, borrador con aviso. Una petición sin respuesta clara (plazo agotado, corte, error 5xx) no se reenvía y
    cuenta; un rechazo que no se cobra (sin saldo, demasiadas peticiones, modelo retirado) no cuenta. Con OpenAI dando errores 5xx, a la tercera pasada el artículo queda en borrador. `requeue` devuelve los intentos y aprovecha lo pagado.
    Si entre medias cambian los textos o la paleta de `cover_style.py`, lo guardado con los anteriores se aparta y se pide otra vez con los intentos que queden (seis por artículo en total, también si las variantes cambian de nombre); sin
    ellos, borrador con aviso. Aplicar un plan de `covers` ya revisado sí lo publica, aunque sea de otro estilo.
    Las carpetas de artículos ya publicados se pueden borrar.
  - **Programados antes de este cambio**: uno del publicador que aún lleve la portada antigua **no sale** a su hora. Se retiene, llega un aviso a
    Admin (y un recordatorio al día) y los demás salen igual. Al cambiarle la portada con `covers`, sale en los 5 minutos siguientes. Deshacer la portada de uno programado también lo retiene.
  - Si aun así no hay ninguna, el artículo se queda **en borrador** sin portada y llega el aviso al canal Admin con el motivo (nunca la traza ni
    la clave). Con la IA caída, se para la pasada, como con cualquier otro paso.
  - Ese borrador **no se reintenta solo** (`needs_review`). Genera la portada con `covers --slug <slug>` (abajo) y prográmalo en el panel, o
    devuélvelo a la cola con `requeue`.
  - **Coste**: unos 0,016 USD por imagen en `medium`, 0,05 por artículo con sus tres variantes y la revisión. Se genera al final del montaje, así
    que si antes falla Amazon, el quitafondos o Storage no se gasta. Probado en `high` (0,04 por imagen): no se ve mejor.
  - Se sube en WebP (calidad 70, unos 30 KB) a `blog-images/autopublish/<slug>/portada-<variante>-<id>.webp`. La imagen para compartir es la portada.
  - **Artículos creados en el panel** (excepción aceptada): la portada es la que sube la persona, y salen con ella a su hora, sea o no ilustrada. Tampoco se
    retiene uno del publicador si alguien le puso otra portada a mano. Para ponerles una ilustrada, `covers --slug <slug>`.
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
   escalón. En este recorte los huecos (un anillo) quedan vacíos y se quitan las tiras finas de suelo casi blanco.
3. **Foto original en tarjeta clara**: sale la foto entera sobre una tarjeta blanca de esquinas redondeadas si:
   - la foto no tiene fondo liso;
   - hay una zona grande que puede ser sombra o carcasa y no se puede saber;
   - la máscara se ha llevado un bloque de fondo: más de la mitad de su contorno cae en pleno fondo liso;
   - **el borde saldría a escalones**: más del 2 % del contorno casi no se distingue del fondo y ningún modelo lo ve en la foto
     normal. Ahí el borde lo dibujan los bloques del JPEG. Es el caso del QNAP TS-233.

Lo que cruza la foto de lado a lado cuando el producto no llega a los lados (el borde de un monitor bajo una webcam) es el soporte, no
producto: si solo falta eso, el recorte normal se queda como está.

Solo se decide qué píxeles se ven; nunca se pinta producto. El log dice cómo salió cada foto. Con las 74 fotos del publicador que tenían
original en Amazon el 2026-12-22, que son las que sirvieron para ajustar los umbrales: 50 salen con el recorte normal, 21 rehechas y 3 en
tarjeta (QNAP TS-233, Deco BE65 y proyector Thunrlge; ninguna salía bien antes). Cuatro siguen con defectos visibles: ver
«Problemas conocidos».
Validado después, sin reajustar nada, con otras 40 fotos de productos de la cola: 27 con el recorte normal, 8 rehechas y 5 en
tarjeta. Ninguna pierde producto que hoy se vea; una sale algo peor (Fanttik E1 Max) y otra sigue sin su conector (RØDE Wireless Micro).

### Si se cae la IA, el quitafondos, Amazon, Drive o Storage

El **quitafondos** se trata igual que la IA: si no responde, tarda demasiado, se queda sin memoria o devuelve algo que no es una máscara,
la pasada se para, la carpeta sigue en la cola y llega un solo aviso («parado porque el quitafondos no funciona», con la carpeta, la foto y el
motivo). Antes de
montar cada artículo se le pide una máscara de prueba con cada modelo, así que normalmente se sabe sin haber gastado IA ni subido fotos. Lo
mismo si falta `numpy` porque no se ha reconstruido la imagen. Código: `CutoutUnavailableError`. Un problema de una foto concreta (sin
foto en Amazon, en blanco) sigue dejando solo ese artículo en borrador.

«La IA no funciona» y «el producto no se confirma» son cosas distintas:

- **Caída general** (modelo retirado, clave, cuota, OpenAI caído tras 2 reintentos, parámetros que el modelo no admite):
  la pasada se para, la carpeta **sigue en la cola** y no se crea ningún borrador. Llega **un** aviso al canal Admin con el
  motivo real (`gpt-5-nano: HTTP 404 model_not_found …`) y, si sigue caída, un recordatorio cada 24 h. La hora del último
  aviso, y de qué servicio es, se guarda en `blog_drive_imports` (fila `aviso-ia-caida`, estado `error`; no es una carpeta: ni `status`, ni los
  pendientes, ni `requeue` la tienen en cuenta), así que reiniciar el
  scheduler o lanzar `run-job` a la vez no lo repite; se borra cuando un artículo se monta bien. El job lo
  reintenta cada hora y sigue solo cuando la IA vuelve. Código: `infrastructure/openai_chat.py` y `AIUnavailableError`.
- **Problema de un artículo** (respuesta ilegible, contenido rechazado): solo ese artículo se queda en borrador.

Modelo retirado: mira el sustituto y el precio en la [lista de OpenAI](https://developers.openai.com/api/docs/deprecations),
cambia `BLOG_AUTOPUBLISH_AI_MODEL` y `BLOG_AUTOPUBLISH_WRITER_MODEL` (o `BLOG_AUTOPUBLISH_COVER_MODEL`) en el `.env` del
NAS y recrea el scheduler (`up -d --no-deps --force-recreate buenchollo-scheduler`; un `restart` no relee el `.env`).
El modelo tiene que admitir `reasoning_effort` y, para las portadas, imágenes.

**Amazon, Google Drive y Supabase Storage** se tratan igual (`CatalogUnavailableError`, `SourceUnavailableError`,
`StorageUnavailableError`): un corte de red, un 429, un 5xx o una credencial rechazada paran la pasada sin crear borradores, con un aviso y un
recordatorio cada 24 h. A Amazon se le hace una búsqueda de prueba antes de gastar IA. «Google Drive no funciona: HTTP 400 invalid_grant»
significa que hay que volver a autorizar Drive ([`BLOG-DRIVE-OAUTH.md`](BLOG-DRIVE-OAUTH.md)). Una búsqueda sin resultados no es una caída: ese
producto pasa a buscar sustituto.

**Un fallo de una carpeta que no es de ningún servicio** no la descarta ni para la cola: se prueba la siguiente y llega un aviso al día con las
carpetas y el tipo de error.

## Configuración

Variables en el `.env` del NAS (ver [`04-configuration.md`](../project/04-configuration.md)):

| Variable | Valor |
|---|---|
| `BLOG_AUTOPUBLISH_ENABLED` | `true` para activar el job |
| `BLOG_AUTOPUBLISH_AUTHOR_ID` | UUID del perfil que firma (un admin) |
| `BLOG_AUTOPUBLISH_AI_MODEL` / `BLOG_AUTOPUBLISH_WRITER_MODEL` | `gpt-6-luna` (usa `OPENAI_API_KEY`) |
| `BLOG_AUTOPUBLISH_COVER_MODEL` / `BLOG_AUTOPUBLISH_COVER_QUALITY` | `gpt-image-2.5-flare` / `medium` (portadas) |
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
  vayan ahí. Para no hacerlo en la primera pasada: `docker exec buenchollo-rembg rembg d isnet-general-use u2net`.
- **Un proceso por máscara** (`scripts/rembg_server.py`, montado en el contenedor): `rembg s` mantiene el modelo cargado y, aun con
  `--max-sessions 1`, carga el nuevo antes de soltar el anterior. El servidor propio lanza un proceso por petición, de uno en uno, que
  termina al acabar. En reposo no hay ningún modelo en memoria y arranca al momento. Una foto de más de 20 MB recibe un 400: lee y
  descarta hasta 100 MB para que llegue el motivo. Si solo cambia este script, basta con `restart` de `buenchollo-rembg`.
- **Desplegar y volver atrás**: recrea `buenchollo-rembg` y el scheduler a la vez (`up -d`, no `restart`), porque desde la PR #187 usan otra
  dirección (`/mask` en vez de `/api/remove`). Al volver atrás es obligatorio: con el rembg nuevo, el código anterior toma cada
  foto por fallida y deja hasta 3 borradores por hora.
- **Memoria**: `mem_limit` y `memswap_limit` de 1000 MB. Si un proceso se pasa, muere solo él, el servidor responde un 500 y la pasada se
  para con aviso. Medido en el NAS el 2026-12-22 a las 21:50, con ese tope y la secuencia isnet, u2net, isnet, isnet, u2net, isnet:

  | | Memoria del proceso | Tiempo |
  |---|---|---|
  | isnet | 744-795 MB | 13-14 s (18 s la primera) |
  | u2net | 507 MB | 7-8 s |
  | En reposo | menos de 20 MB | |

  El tope no se tocó y al NAS le quedaron siempre más de 1,2 GB disponibles. El servidor anterior ocupaba 1 GB de RAM y 1,2 GB de swap
  (lo que se liberó al pararlo). No bajes el tope: con 700 MB isnet no cabe (probado en el PC).
- **Tiempo por foto** en el NAS: unos 20 s con el recorte normal y 35 s con el rehecho, más las descargas y el cálculo de
  `cutout.py`: 37 s de media en la práctica. La prueba inicial añade unos 20 s por artículo.
- La 2.0.89 devuelve 500 en cada petición con `rembg s` (FastAPI 0.165.1 con OpenTelemetry 1.46.0), y `rembg_server.py` usa piezas internas
  de la 2.0.88: antes de subir el tag, pruébalo con un contenedor temporal en la red del compose.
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
| `… covers --dir backups/<nombre> [--dry-run \| --undo]` | Cambia las portadas de los publicados y programados por ilustradas (ver abajo) |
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

Solo toca las fotos que subió el publicador; las puestas a mano se dejan. Se ejecuta desde `buenchollo-scheduler` y **por tandas**: unos
pocos artículos cada vez con `--slug`, cada tanda en su carpeta. En el NAS salen a unos 37 s por foto (58 fotos en 36 min el 2026-12-23). Varios artículos van
tras **un solo** `--slug`; si se repite la opción, solo cuenta la última. Empieza después de cada
pasada del publicador (minuto 40) y acaba antes de la siguiente, y nunca entre las 20:45 y las 21:15: el quitafondos atiende de uno en uno
y la pasada esperaría su turno hasta agotar el plazo.

1. `recut --dir backups/recut-<fecha> --dry-run [--slug <slug> <slug> …] [--include <ASIN> …]`: baja cada foto de Amazon, la recorta y deja
   `original`, `actual.webp` y `nuevo.webp` de las que cambian, más `plan.json`. No escribe en la web. `--include` rehace también fotos
   cuyo contorno está bien (para quitar manchas). El plan se guarda foto a foto: si se corta, repite el mismo comando y sigue por donde iba
   (reintenta las que dieron error). Un plan ya aplicado no se puede ampliar: usa otra carpeta.
2. **Mira las fotos** de la carpeta.
3. `recut --dir backups/recut-<fecha> [--skip <ASIN> …]`: publica justo lo revisado. Cada artículo es una transacción, con copia de su
   contenido en `copias/`; la foto nueva lleva otro nombre (las URL tienen un año de caché) y la anterior no se borra. La fecha de
   actualización del artículo no cambia. Se puede repetir.
4. `recut --dir backups/recut-<fecha> --undo`: vuelve a las fotos anteriores y respeta lo que se haya editado entre medias.

Hecho el 2026-12-23 con las 26 fotos malas (`backups/recut-20261223-1` a `-14`; con `--include B09BTTVJLX B0991GVBYK` para BenQ GS50 y Ecowitt,
que tenían manchas).

### Cambiar las portadas publicadas (`covers`)

Del más reciente al más antiguo, los artículos publicados y programados que aún no tienen portada ilustrada. Con `--again`, también los que ya la tienen; con `--slug`, solo esos, en cualquier
estado. No cambia el texto, el slug ni las fechas (tampoco la de actualización). Se ejecuta en `buenchollo-scheduler`; no usa el quitafondos ni Drive.

1. `covers --dir backups/portadas-<fecha> --dry-run [--limit N] [--again | --slug <slug> …]`: guarda la portada actual (`anterior.webp`), genera las tres
   variantes y elige una. No escribe en la web. Deja `plan.json` y **`revision.html`**, que se abre en el navegador con la anterior y las tres nuevas.
   Tarda 35-40 s por artículo. Se guarda imagen a imagen: si se corta o lo paras, repite el mismo comando y sigue por donde iba, sin pagar
   otra vez lo hecho. Los que dieron error se reintentan hasta el tope de dos imágenes por variante; para pasar de ahí, otra carpeta.
2. **Mira `revision.html`.** Enseña también las que la IA rechazó y por qué. Puede haber artículos con menos de tres variantes.
3. `covers --dir backups/portadas-<fecha> [--skip <slug> …] [--choose <slug>=uso …]`: sube las tres variantes y publica la elegida, un
   artículo por transacción. `--choose` cambia la elegida, también después de publicar. Se puede repetir.
4. `covers --dir backups/portadas-<fecha> --undo [--slug <slug> …]`: vuelve a la portada, el alt y la imagen para compartir anteriores.

Si algún artículo no queda como se pedía (no se pudo generar, archivo dañado, portada cambiada a mano, ya no existe, o alt o imagen para compartir editados), termina con `INCOMPLETO` y código 1.
Un argumento que no haría nada en ese modo (p. ej. `--slug` al aplicar) o un slug que no está en el plan se rechazan sin tocar nada.

**Los programados, antes de su hora.** Empieza siempre por ellos, con el `--slug` que da la consulta de abajo (uno retenido puede no ser de los primeros con `--limit`). Genera, revisa y aplica, y comprueba que
llevan la nueva antes de que venzan: no debe quedar ninguna fila con `/portada-<id>.webp` sin variante en

```sql
BEGIN READ ONLY;
SELECT slug, scheduled_for, cover_image_url FROM blog_posts WHERE status = 'scheduled' ORDER BY scheduled_for;
ROLLBACK;
```

**Primera vez, con uno solo.** Tras aplicarlo, mira su tarjeta en el blog, el artículo, el carrusel si está en él (recorta la imagen a otra proporción en móvil)
y la imagen para compartir.

- **Ninguna de las tres vale**: al aplicar, `--skip <slug>`; luego repite con `--slug <slug>` en otra carpeta.
- **Portada cambiada a mano** después de generar: no se toca, ni al aplicar ni al deshacer.
- **Un solo proceso por carpeta**: generar, aplicar y deshacer la ocupan; un segundo comando se para. Ejecútalo siempre en `buenchollo-scheduler`: el bloqueo
  no se ve entre el NAS y un PC que use el share.
- **Descargas**: solo de nuestro Storage y de Amazon. Un artículo con la portada en otro sitio da error y se queda como está.
- **Caché**: el archivo lleva otro nombre, así que la web la enseña al recargar; una lista del blog ya abierta tarda hasta 60 s. El anterior no se borra. Los enlaces que ya se compartieron en redes
  conservan la imagen vieja hasta que cada red vuelva a leer la página.
- **Imagen para compartir**: se vacía para que sea la portada. 14 artículos antiguos tenían ahí un nombre de archivo en vez de una dirección, y
  al compartirlos no salía imagen.
- **Artículo abierto en el panel** desde antes de aplicar o deshacer: al guardar solo se envía lo editado, así que la portada se respeta. Si lo editado es la portada,
  su alt o la imagen para compartir, no se guarda y pide recargar.

#### Copias del cambio del 2027-01-02

En el share, en `buenchollo-api/backups/` (fuera de git; **no las borres**: sin ellas no funciona `--undo`). Cada carpeta lleva `plan.json`, `revision.html` y, por
artículo, la portada anterior (`anterior.webp`) y las tres variantes.

| Carpeta | Artículos |
|---|---|
| `portadas-20270102-piloto` | `mejores-nas-domesticos-2027` |
| `portadas-20270102` | 38 aplicados; los 4 de las dos siguientes están en el plan, pero sin aplicar |
| `portadas-20270102-repetidas` | `mejores-monitores-gaming-27-240hz-2026`, `mejores-enchufes-inteligentes-matter-2026`, `mejores-camaras-para-coche-de-2026---guia-de-dash-cams` |
| `portadas-20270102-repetidas2` | `estaciones-meteorologicas-wifi-2026` |
| `portadas-20270102-capturas` | Capturas de la web y estado de los artículos antes y después |

Volver a las anteriores (todas; con `--slug <slug>`, solo esas, en la carpeta que le toca). Las antiguas siguen en Storage:

```bash
for d in portadas-20270102 portadas-20270102-repetidas portadas-20270102-repetidas2 portadas-20270102-piloto; do
  sudo -n /volume1/@appstore/ContainerManager/usr/bin/docker exec buenchollo-scheduler \
    python scripts/blog_autopublish.py covers --dir backups/$d --undo
done
```

Antes de que salga el artículo del piloto (2-ene a las 21:00), deshacer el suyo lo retiene.

#### Rehacerlas todas con el estilo azul (pendiente)

Con el código nuevo desplegado en `buenchollo-scheduler` (antes no: saldrían con el estilo anterior):

1. `covers --dir backups/portadas-<fecha>-azul --dry-run --again`: todos los publicados y programados, unos 30 min y 2 USD. Si se corta, el mismo comando
   **con `--again`** sigue por donde iba.
2. Mira `revision.html`, y después aplica con `--skip` y `--choose`. Las que fallen, otra vez con `--slug` en otra carpeta.

Para deshacer, **al revés de como se aplicaron**: primero estas carpetas (vuelve a las recargadas) y luego, si se quieren las fotos, las del 2027-01-02. En otro orden,
los artículos que están en las dos no se tocan y sale `INCOMPLETO`, pero los que solo están en la antigua sí vuelven a su foto.

## Problemas conocidos

- **Nombres que pueden quedar cortos**: «Xperia 1 V» y «5 V» (la V se lee como voltios), «Smart Band 9 Pack», «70mai» y otros dos casos. Detalle en la TD-123
  ([`10-technical-debt.md`](../project/10-technical-debt.md)).
- **Marco de un monitor a escalones** (ASUS XG27AQDMES, 2026-12-27; foto corregida a mano). isnet solo vio el logotipo y el pie, y u2net,
  la pantalla sin todo el marco negro. El recorte rehecho recupera lo que no es del color del fondo, pero descarta los trozos de menos de
  5 px de ancho por si son ruido, y ahí el marco ronda esa medida: queda donde llega y falta donde no. Se pierde cerca del 2 % del producto y
  nada lo detecta, porque el control del borde solo mira contornos poco contrastados.
- Recortes que mejoran o se mantienen, pero siguen con defectos: **Ecowitt WS2910** (casi no se ve una cazoleta del anemómetro y falta un
  icono de nube en la pantalla; como hoy), **RingConn Gen 2** (el hueco del anillo sale gris, como hoy, y ahora con motas blancas: el recorte
  normal no vacía los huecos), **RENPHO con pantalla grande** (falta un tramo fino del borde superior) y **Sainlogic SA9** (dientes y restos
  blancos en el mástil).
- La tarjeta por fondo sobrante solo salta si la máscara se lleva fondo por casi todo el contorno; un trozo pegado a un solo lado puede pasar.
- En un recorte normal con el borde a medio borrar, hacer opaco el interior puede marcar una línea o una muesca (Fanttik E1 Max).
- El recorte rehecho puede dejar algún diente pequeño en el borde, y un accesorio de la foto que antes faltaba hace el producto más pequeño. Un detalle por debajo del 1,5 % del producto (un cable fino) se puede perder sin aviso.

- Los motivos de los H4 los escribe la IA cuando el Markdown no los trae («Nombre: motivo»).
- Algunas fotos de Amazon son pequeñas (≈260 px); salen nítidas pero no grandes.
- Un post en borrador (`needs_review`) no se reintenta: corrígelo en el admin y publícalo o prográmalo; la siguiente
  pasada mueve la carpeta.
