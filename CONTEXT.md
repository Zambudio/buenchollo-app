# Lenguaje de dominio de BuenCholloTech

Glosario canónico del producto. Define los términos funcionales; los detalles técnicos viven en `docs/` y en los ADR.

## Catálogo y publicación

**Chollo**:
Oferta tecnológica curada que puede publicarse en la web y difundirse a otros canales.
_Evitar_: Anuncio, producto, post.

**Publicación (web)**:
Que la ficha pública de un chollo exista y se pueda abrir y encontrar en el buscador. Un chollo está publicado si está en oferta o sin oferta; los borradores y los programados no lo están. Es independiente de su difusión en Telegram y redes.
_Evitar_: Activo, cuando se hable de publicación.

**Estado comercial**:
Si la tienda tiene ahora mismo el producto en oferta según las reglas de oferta: **En oferta** (`active`) o **Sin oferta** (`expired`). Lo decide la revisión diaria de precios; no despublica la ficha.
_Evitar_: Caducado, borrado.

**Sin oferta**:
Chollo publicado que hoy no cumple las reglas de oferta (subió de precio, sin stock, ya no rebajado o fecha de fin pasada). Su ficha muestra el último precio comprobado como precio actual, nunca como precio de oferta; sale en la búsqueda por texto, separado de las ofertas, y no en los listados de ofertas. Vuelve a estar en oferta sola si cumple de nuevo las reglas.
_Evitar_: Caducado, expirado.

**Borrador aparcado**:
Borrador que dejó el sistema al cancelar automáticamente una publicación programada por precio elevado, falta de stock u oferta o descuento por debajo del mínimo. La revisión diaria lo sigue comprobando y lo publica como «Sin oferta» o «En oferta» cuando el producto vuelve a estar disponible; en el segundo caso entra en la cola automática. El que no llegaba al descuento mínimo espera en borrador hasta que llegue. Un borrador creado o cambiado a mano nunca se publica solo.
_Evitar_: Borrador, a secas, cuando se hable de este caso.

**Publicación programada**:
Publicación futura de un chollo, con fecha, canal de Telegram y contenido editable antes de ejecutarse. Un chollo tiene como mucho una pendiente. Si el chollo ya está publicado, programarlo de nuevo no lo saca de la web: solo lo relanza a las redes y renueva su fecha de publicación.
_Evitar_: Tarea programada, cron, anuncio programado.

**Publicación automática**:
Chollo que el sistema busca en Amazon, filtra, redacta y publica solo, según el modo elegido en el panel: apagado, prueba (muestras al canal Admin) o en marcha. Lo contrario es una publicación **manual**, la que prepara el administrador; una manual nunca se frena ni se mueve por una automática.
_Evitar_: Publicación programada, que es la que tiene fecha y hora, sea manual o automática.

**Chollo que vuelve**:
Chollo del dueño que la revisión diaria mete en la cola automática porque vuelve a estar en oferta o baja más («vuelve a bajar»), o porque se programó y no llegó a salir («programado que no salió»). Al publicarse se actualiza su ficha; no se crea otra.
_Evitar_: Reactivación, que es solo volver a estar en oferta en la web.

**Mensajero**:
Servicio que escribe en el canal principal de Telegram con la cuenta del dueño para conservar los iconos animados. Si no puede, publica el bot; nunca los dos.
_Evitar_: Bot.

**Cola del Canal de WhatsApp**:
Chollos difundidos en Telegram que esperan su turno para salir en el Canal de WhatsApp, que publica a ritmo de persona (uno cada 20 min como mínimo y un tope diario). Si se acumulan, sale primero el más reciente. Un chollo que pasa a «Sin oferta» o cuya fecha de fin ya pasó mientras espera no se publica: se descarta y se avisa al canal Admin. Lo que no es de un chollo, como el resumen semanal, no se descarta.
_Evitar_: Cola de Telegram, programación.

**Tarea programada**:
Proceso recurrente de mantenimiento, como la revisión periódica de precios. No representa una publicación pendiente.
_Evitar_: Publicación programada, cron cuando se hable del concepto funcional.

**Tienda**:
Comercio de procedencia del chollo.
_Evitar_: Vendedor, proveedor.

**Buscar en otras tiendas**:
Consulta que hace el visitante, al pulsar un botón en la búsqueda, a Amazon y a los catálogos de otras tiendas. Sus resultados son ofertas ajenas: no son chollos, no se guardan como tales ni tienen ficha.
_Evitar_: Comparador, chollo.

**Categoría**:
Clasificación principal de un chollo.

**Subcategoría**:
Clasificación dependiente de una categoría; nunca se selecciona fuera de su categoría principal.

## Audiencia y atribución

**Visita**:
Carga pública válida de una página registrada por la analítica propia.
_Evitar_: Visitante, sesión.

**Visitante único**:
Navegador distinto identificado de forma seudónima dentro del periodo consultado.
_Evitar_: Usuario, persona única.

**Sesión**:
Bloque de navegación de un visitante en el que se conserva el primer origen de entrada.
_Evitar_: Visita.

**Procedencia**:
Origen atribuido al inicio de una sesión, por ejemplo Telegram, buscador, referencia externa o acceso directo.
_Evitar_: Referer como término funcional.

**Entrada Telegram**:
Acceso que pasa por la ruta canónica `/telegram` y conserva Telegram como procedencia aunque después navegue por la web o el blog.

**Dispositivo excluido**:
Navegador marcado por el administrador para que su actividad interna no contamine las métricas de audiencia.
_Evitar_: Usuario bloqueado.

## Contenido y comunidad

**Artículo**:
Contenido editorial del blog, independiente de un chollo aunque pueda incluir recomendaciones afiliadas.
_Evitar_: Post cuando pueda confundirse con una publicación de Telegram.

**Artículo destacado**:
Artículo que el administrador marca para el carrusel de la portada del blog. Los huecos del carrusel se completan solos; esos artículos no son destacados.
_Evitar_: Popular, más leído.

**Alerta**:
Regla creada por un usuario para detectar chollos que cumplen sus criterios.
_Evitar_: Notificación.

**Notificación**:
Aviso generado cuando una alerta coincide o cuando el sistema comunica un evento al usuario.
_Evitar_: Alerta.
