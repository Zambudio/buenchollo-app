# ADR-027: Publicador automático del blog desde Google Drive

- **Estado:** aceptada (2026-12-07), en producción desde ese día
- **Relacionadas:** [ADR-011](ADR-011-blog-tiptap-editor.md) (blog y editor Tiptap),
  [ADR-012](ADR-012-motor-tareas-programadas.md) (tareas programadas),
  [ADR-013](ADR-013-motor-ia-unificado-omniroute-modelos-gratuitos.md) (motor de IA),
  [ADR-023](ADR-023-bus-de-eventos-entre-modulos.md) (bus de eventos)

## Contexto

Los artículos del blog se escriben fuera (ChatGPT o Claude) y se guardan en Drive, en «BLOG Buenchollo/Sin publicar».
Pasarlos al editor a mano lleva tiempo: maquetar cada producto, buscarlo en Amazon, quitar el fondo a la foto, montar
la ficha de compra, elegir la portada y rellenar el SEO. El dueño quiere que salgan solos a las 21:00, con un
calendario según los pendientes, y que la carpeta pase a «Publicados».

## Opciones

1. **Seguir a mano.** Sin código, pero es el trabajo que se quiere quitar.
2. **Importar con el motor de IA unificado (ADR-013)** y modelos gratuitos. Los modelos gratuitos no ven imágenes de
   forma fiable (portada) y el fallback cambia de modelo entre ejecuciones; las decisiones deben ser repetibles.
3. **Módulo propio `blog_autopublish`** en el monolito, con un job del scheduler, puertos para Drive, Amazon, rembg,
   Storage y la IA, y lógica pura para el Markdown, el calendario, el emparejado y el documento Tiptap. La IA es el
   modelo más barato de OpenAI y solo decide o redacta lo imprescindible.

## Decisión

Opción 3.

- **Escritura**: el post se crea y programa con `BlogPostService` (las mismas validaciones y la misma programación
  nativa que el editor). El módulo no publica: lo hace el job `publish_scheduled_blog_posts`.
- **Plantilla**: la del artículo de referencia de VR (H3 de sección, H4 «Producto: motivo», foto centrada sin
  fondo, listas en párrafos y ficha `productRecommendation` manual con el enlace largo de afiliado).
- **Productos**: filtro determinista (marca + código de modelo en el título de Amazon, sin packs). La IA solo elige
  entre lo que pasa ese filtro. Producto ausente: sustituto equivalente redactado con los datos de su ficha; si no
  hay, se quita; con menos de 2, borrador con el texto original completo (lo arregla una persona).
- **Idempotencia**: tabla `blog_drive_imports` (una fila por carpeta, `drive_folder_id` único) y comprobación de slug. La
  reserva de una carpeta se renueva cada 5 min y caduca a los 30 sin señal: un plazo fijo no servía, porque un artículo de 8 productos puede
  pasar de 3,5 h en el peor caso.
- **Fallos**: el post queda en borrador, el registro guarda lo que falta y se avisa al canal Admin con `AdminAlert`. Una carpeta duplicada
  avisa y no se archiva sola. El fallo de una carpeta no impide probar las siguientes.
- **IA caída** (2026-12-22): un fallo general de OpenAI lanza `AIUnavailableError`, para la pasada sin consumir la cola y manda un
  solo aviso (persistido en `blog_drive_imports`); no se confunde con una duda sobre el artículo. Con el **quitafondos caído** se hace
  lo mismo (`CutoutUnavailableError`) y, desde el 2026-12-24, también con Amazon, Drive y Storage.
- **Tipo del sustituto** (2026-12-22): lo deciden la única categoría dominante de Amazon y el título, no la IA; si hay empate o mezcla, no hay sustituto.
- **IA**: `gpt-6-luna` (`gpt-5-nano` hasta que OpenAI lo apagó el 2026-12-11) para decidir y redactar, por coste. El modelo de redacción es configurable
  (`BLOG_AUTOPUBLISH_WRITER_MODEL`).
- **Portada ilustrada, siempre generada** (2027-01-02, decisión del dueño; antes, la foto de la carpeta o una generada realista): estilo de la
  cabecera de la web, tres variantes y revisión automática. Las fotos de los productos las ve la IA que describe la escena, no la que pinta:
  dárselas copiaba los logotipos en casi todas las pruebas y costaba el doble. Los publicados se cambian con `covers`, en dos pasos como `recut`.
  Lo pagado se guarda en disco (`backups/`, en el volumen de la API) y no en la base de datos: solo lo usa el proceso que tiene la carpeta, hay que
  guardar las imágenes de todos modos y evita una migración. La retención de programados con la portada antigua la conecta `app/scheduler.py`
  al job del blog, que no conoce al publicador.
- **rembg** en su propio contenedor, sin puerto ni secretos; modelo `isnet-general-use` (el de por defecto, BRIA,
  es de uso no comercial). Un proceso por máscara que termina al acabar (`scripts/rembg_server.py`) y tope de 1000 MB: el servidor de
  rembg llega a tener dos modelos en memoria al cambiar de uno a otro, y al NAS no le sobra.
- **Recorte comprobado** (2026-12-22): lo que quita el modelo se contrasta con el color del fondo. Si falta producto, se rehace con isnet,
  `u2net` y una pasada con los blancos oscurecidos; si no es fiable o el
  borde saldría a escalones (producto que se confunde con el fondo), la foto original entera en una tarjeta clara. Descartado, medido con
  74 fotos reales: `u2net` solo (acierta en cajas blancas y falla en otras), BiRefNet-lite (12 GB de pico en el PC, el NAS tiene 5,6 GB, y
  también falla en cajas blancas) y quitar solo el color del fondo (deja sombras y huecos). Un servicio de pago no se consideró.

## Consecuencias

- Un contenedor más (`buenchollo-rembg`, ~1 GB de imagen) y una dependencia nueva (`resvg-py`; retirada el 2026-12-07 en #168, cuando las portadas pasaron a ser siempre fotos y dejaron de convertirse SVG).
- Drive necesita un refresh token OAuth con permiso `drive` en el `.env` del NAS.
- La calidad de los textos de sustitutos depende del modelo barato. Como no hay revisión humana, cada sección
  reescrita pasa una comprobación por afirmación (dos veredictos de nano contra la ficha; solo queda lo que ambos
  respaldan) y un filtro determinista (cifras que no constan en la ficha y frases sobre «la ficha» fuera). Es
  conservadora: a veces quita una frase correcta, y una afirmación sin cifras que nano dé por buena dos veces aún
  puede salir.
