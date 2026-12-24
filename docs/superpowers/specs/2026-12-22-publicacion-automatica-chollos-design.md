# Publicación automática de chollos — diseño y plan

- **Fecha**: 2026-12-22 · **Estado**: desplegado (#188) y en marcha desde el 2026-12-23
- **Rama**: `Zambudio/chollos-automaticos`, desde `develop` (`8eec7ff`)
- **Se instaló apagado.** Se encendió aparte, desde el panel. Cómo funciona hoy: [`PUBLICACION-AUTOMATICA.md`](../../guides/PUBLICACION-AUTOMATICA.md).

En este documento **[V]** es un dato comprobado (código, API o consulta de solo lectura en producción, 2026-12-22), **[C]** un cálculo hecho con datos comprobados y **[S]** una suposición sin demostrar.

## 0. Lo que cambió al aprobarlo y al desarrollarlo

**Esta sección manda sobre el resto del documento.** Lo demás queda como se propuso.

### Decisiones del dueño

| Tema | Queda así |
|---|---|
| Enlace | `🛒 Ver en Amazon` (con el icono de Amazon, desde el 2026-12-23) con la URL dentro, como Chollorreria, siempre con nuestro tag. WhatsApp, Facebook e Instagram, como hoy. Solo en lo automático |
| Descuento | **Mínimo 20 %** (15 % si el precio anterior es ≥300 €) y **máximo 50 %**, los dos incluidos. El mínimo se compara exacto (19,95 % se descarta) y el máximo, redondeado a un decimal: 50,04 % entra y 50,1 % no, para no perder ofertas a mitad de precio como 24,99 € frente a 49,99 €. Sustituye a § 5.5, puntos 3-5 |
| Calidad | Lista de marcas revisada y editable en el panel, con destacadas (`*`) que puntúan más. Sustituye a § 5.5, punto 7 |
| Ritmo | **15, 30 o 60 min.** 15 con ≥16 listos de ≥4 familias; 30 con ≥8 de ≥2; si no, 60. Para volver a subir hace falta un 25 % más. Los filtros no se relajan nunca |
| Lo manual | Sigue igual y va a Admin. Cierra § 11 |
| Iconos animados | Se pierden cuando publica el bot; aceptado para lo automático |

### Decisiones menores del desarrollo

1. **Filtros medidos**: se guarda cuántos productos descarta cada filtro y cuántos caen solo por ese. Se ve en el panel.
2. **Colas de redes con `sending_at`**: tras una caída a mitad de envío, WhatsApp, Facebook e Instagram tampoco repiten.
3. **Envío sin confirmar** (caída entre enviar y anotar): se da por publicado y no se reenvía. Si era manual, llega un aviso a Admin.
4. **Lo automático solo sale con la tarjeta de precio**; sin tarjeta, vuelve a la cola.
5. Editar a mano una programación automática la convierte en manual. Si ya se está enviando, la API responde 409.
6. Una automática con más de 15 min de retraso vuelve a la cola.
7. El precio anterior se comprueba también al publicar, no solo el actual.
8. Pulsar «Prueba» otra vez pide otra tanda de 10.
9. Un título sin traducir (francés, italiano o alemán) se descarta. Salió en la muestra real.
10. Si la IA no da una categoría válida se usa la de la búsqueda, en vez de descartar.

### Lo que cambió con la revisión independiente (2026-12-23)

1. **Una automática no toca la ficha que reutiliza hasta que el envío sale.** Lo que va a cambiar se guarda en `scheduled_deals.auto_data`, junto con la programación anterior, que se recupera si la automática no sale o se borra desde el calendario. Sustituye a «recupera su estado anterior» (§ 5.7).
2. **La tarjeta se genera antes de reservar el envío**: una caída ahí se recupera sola. Tras la reserva solo queda hablar con Telegram. Instagram pregunta por el contenedor antes de darlo por publicado.
3. **El vendedor se compara justo antes de publicar** y, si cambió, el candidato se descarta. La API de Amazon no dice quién envía el producto, así que no se detecta que el mismo vendedor deje de usar la logística de Amazon.
4. **El aviso de parada** no cuenta las horas fuera de horario y se olvida del fallo cuando vuelve a funcionar.
5. **La cola solo se carga cuando toca publicar** o si algo cambió (§ 5.11).
6. La migración espera 3 s como mucho a tener las tablas; si no, falla limpia y se repite.
7. **Entrega dudosa en Telegram**: la foto original solo se repite por URL si Telegram rechazó el archivo o es seguro que no le llegó. Vale también para lo manual, que además avisa en Admin. En lo automático, una conexión reiniciada también es una duda.

### Qué cambia para lo manual

Solo en caso de avería: un error pasajero de Amazon se reintenta hasta 30 min en vez de fallar, y tras una caída a mitad de envío no se repite el mensaje.

### Muestra real (2026-12-22, 21:23; solo lectura)

73 llamadas a Amazon, sin ningún 429. **643 productos vistos, 164 pasan, 135 distintos** tras unir variantes. No incluye el cruce con lo ya publicado ni el historial de precios.

| Filtro | Descarta | Solo por este |
|---|---|---|
| Marca no admitida | 306 | 71 |
| Sin precio anterior | 190 | 97 |
| Descuento insuficiente | 156 | 51 |
| Descuento de más del 50 % | 44 | 13 |
| Accesorio o recambio | 11 | 1 |
| Sin stock | 9 | 0 |
| Sin precio | 9 | 1 |
| Título en otro idioma | 4 | 1 |

El vendedor no aparece porque la búsqueda ya pide solo lo que envía Amazon. 28 candidatos, el mejor de cada búsqueda y como mucho tres por marca:

| Producto | Marca | Precio | Antes | Dto. | Búsqueda |
|---|---|---|---|---|---|
| Amazon Echo Show 8 (última generación) | Amazon | 109,99 € | 219,99 € | 50,0 % | altavoz-wifi |
| roborock Q10 S5+ Set Robot Aspirador y Fregasuelo 2 en 1 10000 Pa | roborock | 249,99 € | 439,99 € | 43,2 % | robot-aspirador |
| Corsair MP600 Core XT 1TB M.2 PCIe Gen4 NVMe SSD | Corsair | 216,99 € | 389,99 € | 44,4 % | ssd |
| Logitech G G305 Lightspeed Ratón Gaming Inalámbrico | Logitech G | 29,99 € | 59,99 € | 50,0 % | raton-gaming |
| Amazon eero 6+ Router | eero | 179,99 € | 329,99 € | 45,5 % | mesh |
| Corsair HS55 SURROUND Auriculares con Cable para Juegos | Corsair | 39,99 € | 68,99 € | 42,0 % | auriculares-gaming |
| Logitech G G413 TKL SE Teclado Mecánico Gaming | Logitech G | 37,11 € | 69,99 € | 47,0 % | teclado-mecanico |
| POCO C95 Pro, smartphone de 8+256 GB | Xiaomi | 209,99 € | 329,90 € | 36,3 % | smartphone |
| Sony WH-CH730N Auriculares inalámbricos con cancelación de Ruido | Sony | 89,00 € | 149,99 € | 40,7 % | auriculares-anc |
| SteelSeries Apex 3, Teclado RGB para gaming | SteelSeries | 42,59 € | 79,99 € | 46,8 % | teclado-gaming |
| Ninja MAX PRO, Freidora de Aire sin Aceite 6,2L | Ninja | 89,00 € | 149,99 € | 40,7 % | freidora |
| HP OmniBook 3 Ordenador Portátil 16" Ryzen 7 | HP | 759,00 € | 1099,00 € | 30,9 % | portatil |
| HUAWEI WiFi BE3 Pro | HUAWEI | 54,99 € | 99,99 € | 45,0 % | router |
| Logitech G Saitek Paquete de Equipo Pesado | Logitech G | 151,99 € | 249,99 € | 39,2 % | volante |
| Hisense 65E7S, Hi-QLED Smart TV 65 Pulgadas | Hisense | 399,77 € | 579,00 € | 31,0 % | tv |
| Sony BRAVIA Theatre Bar 5 Barra de Sonido 3.1 Canales HT-B500 | Sony | 259,00 € | 399,00 € | 35,1 % | barra-sonido |
| Logitech Webcam C920S Pro HD | Logitech | 56,00 € | 99,99 € | 44,0 % | webcam |
| Logitech Lift Ratón Ergonómico Vertical | Logitech | 39,99 € | 69,99 € | 42,9 % | raton-ergonomico |
| Lenovo LOQ 24-10, Monitor Gaming FHD 23.8" (IPS) | Lenovo | 79,90 € | 119,99 € | 33,4 % | monitor-gaming |
| Logitech MK540 Advanced Combo Teclado y Ratón Inalámbrico | Logitech | 34,99 € | 59,99 € | 41,7 % | pack-teclado |
| Epson EcoTank ET-2955 Impresora de Depósito de Tinta | Epson | 239,99 € | 369,34 € | 35,0 % | impresora |
| MSI mag 275UPDA E14 Monitor Gaming de 27" | MSI | 249,00 € | 352,99 € | 29,5 % | monitor-4k |
| JBL Flip 7, Altavoz Bluetooth portátil inalámbrico Potente | JBL | 102,00 € | 149,99 € | 32,0 % | altavoz-bluetooth |
| JBL Sense Lite, Auriculares Inalámbricos Abiertos True Wireless | JBL | 67,50 € | 99,99 € | 32,5 % | auriculares-deporte |
| HyperX Quadcast 2 Frost | HyperX | 99,99 € | 149,99 € | 33,3 % | microfono |
| Belkin BoostCharge Pro Cargador USB C GaN 70W 3 Puertos Kit de Adaptadores | Belkin | 27,99 € | 44,99 € | 37,8 % | cargador |
| The Crew Motorfest (Nintendo Switch 2) | Ubisoft | 24,99 € | 49,99 € | 50,0 % | nintendo |
| Thermalright TR Levita Vision 360 UB ARGB White | Thermalright | 133,57 € | 231,90 € | 42,4 % | refrigeracion |

**135 es la reserva de una vuelta, no la oferta diaria.** Cuántos chollos nuevos aparecen al día se sabrá en los primeros días.

## 1. Qué se pide

1. El sistema busca, filtra, redacta y publica chollos sin intervención, con el estilo actual.
2. Sale en el canal principal de Telegram, la web, WhatsApp, Instagram y Facebook, sin pasar por el canal Admin.
3. Ritmo: cada 15 min con la cola llena, cada 30 si baja, de 8:00 a 24:00 (hora de España).
4. Lo programado a mano sale siempre a su hora. Lo automático rellena huecos y no sale pegado a lo manual.
5. Un producto no se repite en 7 días, contando tallas y colores como el mismo. A mano sí se puede repetir. El mismo chollo puede salir también en Chollorreria.
6. Tres estados: **apagado** (por defecto), **prueba** (solo canal Admin; no cuenta como publicado) y **en marcha**.
7. Aviso al dueño solo si la publicación se para por un fallo.
8. Lo automático no puede agotar la cuota de Amazon.

## 2. Cómo funciona hoy

```
Dueño busca en Amazon → pega el enlace en el panel → autocompletado (Amazon + IA)
  → retoca y elige hora → fila en scheduled_deals + deal «scheduled»
  → job cada 5 min: comprueba precio y stock (T-5 y T) → tarjeta + Telegram (canal Admin)
  → deal «active» en la web → evento DealPostPublished → colas de WhatsApp, Instagram y Facebook
  → el dueño revisa en Admin y REENVÍA a mano al canal principal
```

| Hecho | Dato |
|---|---|
| Destino de lo programado | 714 de 719 publicados fueron al canal Admin [V] |
| Efecto de publicar en Admin | Ya activa la web y las tres redes (`*_CHANNELS=main,admin`) [V] |
| Canales | Principal: @BuenCholloTech; el bot puede publicar. Admin: supergrupo de revisión [V] |
| Volumen | 8–27 publicaciones al día en los últimos 21 días [V] |
| Horario manual | En punto y algunas a y media, 8:00–22:30 [V] |
| Antelación | p10 12 h · p50 57 h · p90 146 h [V] |
| Cancelados al comprobar | 65 por precio y 25 por stock, frente a 719 publicados [V] |
| Repetidos | 24 de 674 en 60 días; 16 en menos de 7 días [V] |

**Consecuencia para el modo prueba:** enviar una prueba a Admin por el circuito normal la publicaría en la web y en todas las redes. La prueba no puede pasar por el worker ni emitir el evento.

### Qué suele elegir el dueño (784 programados, 60 días) [V]

- Precio: p5 12 €, p25 34,5 €, p50 80 €, p75 174 €, p95 687 €. Todos llevan precio anterior.
- Descuento: p5 11 %, p10 14 %, p25 19 %, p50 27 %, p75 36 %. El 12 % queda por debajo del 15 %.
- El descuento baja con el precio: Informática, con mediana de 340 €, tiene un p25 del 16 %.
- Categorías: Audio 158, Periféricos 136, Informática 98, Smartphones y Tablets 83, Gaming 59, Componentes 47, Electrodomésticos 37, Domótica 36, Redes 30, TV 24, Almacenamiento 21, Wearables 20, Foto 16, Varios 16, Energía 3.
- 327 marcas distintas; 121 con dos o más chollos.

## 3. Límites reales

| Recurso | Dato | Consecuencia |
|---|---|---|
| **Amazon Creators API** | La cuota no es exclusiva de este módulo [V]. Sin 429 en 48 h de logs [V]. [Límite inicial documentado](https://affiliate-program.amazon.com/creatorsapi/docs/en-us/concepts/api-rates): 1 petición/s y 8.640/día; después depende de las ventas. **El límite vigente de la cuenta no se puede consultar.** | Tope propio de 600/día, con margen sobre el límite inicial. Ante un 429, BuenChollo cede. |
| **Oferta** | Sonda de 28 búsquedas: 264 productos, 153 ASIN distintos, 154 con ≥15 % y 125 con ≥20 % [V]. | Hay oferta para arrancar. Sostener 32–64 al día es **[S]**: se mide en prueba y en los primeros días. |
| **Tipo de precio anterior** | 77 % de los rebajados traen `LIST_PRICE` (PVP recomendado), más fácil de inflar [V]. | Se le exige más descuento que a los otros tipos. |
| **Transferencia de Supabase** | La organización superó los 5 GB en diciembre [V]. La gracia acaba el 2027-01-12 y el objetivo es <150 MB/día (TD-74). | Consultas estrechas y pequeñas. Coste añadido: § 5.11. |
| **OpenAI** | `gpt-6-luna`: [0,10 $/M de entrada](https://developers.openai.com/docs/models/gpt-6-luna); 0,50 $/M de salida según terceros. `gpt-4o` se apaga el 2027-01-14 (TD-75). | ~0,001 $ por chollo, ~2 $/mes a 64/día [C, tokens supuestos]. |
| **rembg / NAS** | ~950 MB en uso; quedaban 904 MB libres de 5,7 GB [V]. | No se usa. La foto de Amazon ya trae fondo blanco; basta recortar el margen. |
| **WhatsApp** | Baileys no es oficial e incumple las condiciones de WhatsApp. El riesgo de bloqueo es real y **nadie publica una cifra segura**. Hoy: mínimo 20 min entre envíos y 48/día. | Tope diario propio: 30. |
| **Instagram** | La [documentación de Meta](https://developers.facebook.com/docs/instagram-platform/content-publishing/) cita 50 y 100 publicaciones por API cada 24 h, según la página. Máximo nuestro: 27/día [V]. | Se toma 50 como límite; tope propio: 45. |
| **Facebook** | Sin tope oficial encontrado. Terceros ([Buffer](https://support.buffer.com/hc/en-us/articles/360038388553)) hablan de 25–35/día. Máximo nuestro: 24/día sin errores [V]. | Tope propio: 30. |

## 4. Enfoques

| | A. Chollorreria publica también en BuenChollo | B. Rellenar el calendario con antelación | **C. Cola propia y programación al momento** |
|---|---|---|---|
| Idea | Reutilizar su buscador y enviar por API | Crear `scheduled_deals` para los próximos días | Cola de candidatos; a cada turno se comprueba uno y se crea su programación para dentro de 4 min |
| A favor | Una sola búsqueda en Amazon | Casi sin piezas nuevas | Precio recién comprobado, lo manual manda, mismo publicador |
| En contra | Acopla dos repos y dos BD; departamentos y estilo distintos; si cae uno, caen los dos | Precios viejos (ya se cancela el 11 %), huecos que hay que mover, fichas basura en la web | Módulo y tablas nuevas |

**Se recomienda C.** El chollo automático termina siendo una programación normal, así que tarjeta, texto, web, registro y redes son el mismo código que ya funciona. Lo nuevo es solo decidir qué se publica y cuándo. De Chollorreria se portan las reglas puras (verificación, identidad, ritmo, variedad), no su infraestructura.

## 5. Diseño

```
DESCUBRIR (cada 30 min, 7–23 h)                    PREPARAR (minutos 1, 6, 11… → marca T = +4 min)
Amazon SearchItems → filtros → marca conocida      ¿modo? ¿ventana? ¿toca por ritmo? ¿manual cerca?
→ identidad (padre) → autopilot_candidates         → elegir con variedad → comprobar en Amazon
                                                   → texto IA → PostBuilder
                                                        ├─ prueba  → Telegram Admin, y nada más
                                                        └─ marcha  → scheduled_deals origin='auto', hora T
PUBLICAR (worker actual, en T): comprueba → tarjeta → canal principal → web → evento → redes
```

### 5.1 Módulo `app/modules/deal_autopilot/`

| Archivo | Responsabilidad |
|---|---|
| `domain/rules.py` | Verificación de oferta y puntuación. Puro. |
| `domain/identity.py` | `title_key`, `same_product`, un candidato por producto. Puro. |
| `domain/rhythm.py` | Ventana, marca siguiente, intervalo, hueco frente a lo manual. Puro. |
| `domain/selection.py` | Elegir el siguiente con variedad. Puro. |
| `domain/targets.py` | ~45 búsquedas: palabras, índice de Amazon y subcategoría web. |
| `domain/models.py` | Tres tablas SQLAlchemy. |
| `application/discover.py` | Ronda de descubrimiento. |
| `application/prepare.py` | Turno: elegir, comprobar, redactar, probar o programar. |
| `application/copywriter.py` | Texto y categoría con IA, y su validación. |
| `application/health.py` | Latido, detección de parada y aviso único. |
| `application/admin_service.py` | Cambiar de modo y consultar el estado. |
| `infrastructure/repository.py` · `infrastructure/amazon_search.py` | BD y SearchItems/GetItems con espera, tope y corte por 429. |
| `api/router.py` · `api/schemas.py` | `GET /v1/autopilot/admin/status` y `PUT /v1/autopilot/admin/mode`, con `require_admin`. |

Fuera del módulo se extrae `telegram/application/post_builder.py`: texto, hashtag, entidades y tarjeta. Lo usan la prueba y la publicación real; así el aspecto es el mismo por construcción.

### 5.2 Datos y migración

Una migración Alembic **solo aditiva**, posterior a `20261210120000`, con RLS activado y sin políticas.

**`autopilot_candidates`** (la cola)
`id`, `asin` único, `parent_asin`, `title_key`, `brand`, `title`, `features` jsonb, `image_url`, `images` jsonb, `affiliate_url`, `price`, `previous_price`, `discount_pct`, `basis_type`, `target_slug`, `family`, `score`, `status` (`ready`, `reserved`, `published`, `discarded`), `discard_reason`, `copy` jsonb, `scheduled_deal_id`, `tested_at`, `test_message_id`, `last_seen_at`, `not_before`, `created_at`, `updated_at`.
Índice parcial por `score` donde `status='ready'`. Un `ready` no visto en 24 h caduca. Lo terminado se borra a los 30 días.

**`autopilot_products`** (identidad e historial)
Una fila por ASIN, que no crece con el tiempo: `asin` PK, `parent_asin`, `title_key`, `seen_count`, `min_price`, `max_price`, `sum_price`, `first_seen_at`, `last_seen_at`. Guarda también el padre de los ASIN publicados a mano, que hoy no se conoce.

**`autopilot_state`** (una fila)
`mode` (`off` por defecto), `mode_changed_at`, `mode_changed_by`, `target_cursor`, `amazon_calls`, `amazon_calls_day`, `test_sent`, `heartbeat_at`, `last_failure`, `failing_since`, `incident_alerted_at`. **Si la fila falta, el modo es apagado.**

**`scheduled_deals`**: `origin` (`manual` por defecto, `auto`) y `claimed_at` (nulo). No se añade ningún valor al enum: no se podría revertir de forma limpia.

`deals` no cambia de esquema: los automáticos llevan `source='auto'` y el autor de `blog_autopublish_author_id`.

### 5.3 Interruptor

| | Apagado | Prueba | En marcha |
|---|---|---|---|
| Busca candidatos | No | Sí | Sí |
| Telegram Admin | — | Sí | No |
| Canal principal, web y redes | No | **No** | Sí |
| Crea `deals`, `scheduled_deals`, `telegram_publications` o evento | No | **No** | Sí |
| Bloquea el producto 7 días | — | No | Sí |

- Se cambia en el panel de administración. Vale desde el siguiente turno, sin reiniciar ni tocar `.env`.
- El modo se vuelve a leer justo antes de enviar. Si pasa a apagado, lo automático ya reservado se libera y no sale.
- **Prueba**: primero un mensaje «Modo prueba activado» y después los posts, idénticos a los reales, cada 30 min entre las 8:00 y las 24:00. Máximo 10 por activación. El candidato sigue en `ready` con `tested_at`.
- Salvaguarda: la prueba se niega a enviar si el canal Admin no está configurado o coincide con el principal.
- No se permite pasar a prueba ni a marcha si falta canal, autor o clave de OpenAI; el panel dice qué falta.

### 5.4 Descubrimiento y cuota de Amazon

- ~45 búsquedas repartidas como la selección del dueño. Cada ronda toma 6 y lee 2 páginas; una vuelta completa dura ~4 h.
- Minutos 7 y 37, de 7:00 a 23:00: 33 rondas × 12 = **~396 llamadas/día**.
- Resolver productos padre (GetItems de 10 en 10): ≤10/día. Comprobar en turno y al publicar: ~128/día a 64 chollos. Total ~535; **tope persistido de 600/día**.
- El descubrimiento solo puede gastar hasta 450, para que nunca falte cuota al publicar.
- 1,5 s entre llamadas. Un 429 corta la ronda y se espera a la siguiente: no se insiste.
- El tope cubre solo este módulo; el resto de llamadas de la aplicación van aparte.

### 5.5 Filtros

Todos obligatorios. Umbrales en un solo sitio.

1. Nuevo, con stock, imagen, precio y precio anterior; vendido o enviado por Amazon.
2. Precio ≥12 €.
3. Porcentaje recalculado y coherente con el que da Amazon. ≥90 % se descarta por absurdo.
4. Descuento mínimo:

| Precio anterior | < 300 € | ≥ 300 € |
|---|---|---|
| `WAS_PRICE` o mínimo reciente | 15 % | 12 % |
| `LIST_PRICE` | 20 % | 15 % |

5. `LIST_PRICE` con más del 70 % se descarta por inflado.
6. Historial: con ≥5 observaciones en ≥7 días, el precio no puede superar en más del 5 % la media observada. Sin historial, deciden los puntos 1–5.
7. **Marca que el dueño ya haya publicado** (`source <> 'auto'`), para que el sistema no se amplíe solo. En la muestra, 84 de 100 candidatos la cumplían [V].
8. La IA confirma una categoría de la web. Accesorio que no corresponde a la búsqueda o categoría nula: fuera.
9. Sin borrador manual abierto del mismo producto.

La **puntuación** combina descuento, fiabilidad del precio anterior, distancia al mínimo observado y peso de la categoría en la selección del dueño. Con igual puntuación, gana el visto más recientemente.

### 5.6 Ritmo y variedad

- Marcas de 5 min, con T entre las 8:00 y las 23:55 de `Europe/Madrid` (cambios de hora incluidos).
- **15 min** si hay ≥16 candidatos listos de ≥4 familias (4 h de reserva, lo que dura una vuelta de búsqueda); si no, **30 min**. Para volver a 15 tras bajar hacen falta 20, y así no oscila.
- Se publica en T si han pasado ≥15/30 min desde la última publicación, manual o automática, y no hay una manual en los 15 min siguientes.
- El tiempo se mide **entre marcas**, no entre envíos: si el anterior salió a las 10:00:20, las 10:15 sigue siendo válida.
- Con lo manual cada hora en punto quedan :15, :30 y :45, es decir, hasta 3 automáticos por hora. Techo teórico: 64 al día.
- No van seguidos dos de la misma familia (categoría raíz) si hay alternativa, ni dos de la misma marca. Tampoco más de 3 de una familia entre los últimos 8.
- Como mucho uno de la misma marca y tipo de producto cada 24 h, contando lo manual de antes y de después (añadido el 2026-12-23; `AUTOPILOT_SIMILAR_HOURS`). Se mide desde la hora programada y se aplica a toda la cola, sin tope.
- La prueba usa esta misma selección y cuenta como publicadas sus muestras de los últimos 7 días.
- Si no hay nada que supere los filtros, **no se publica**. La calidad manda sobre la frecuencia.

### 5.7 Convivencia con lo manual

«Mismo producto» es mismo ASIN, mismo padre o misma `title_key` (título sin talla, color ni capacidad cosmética, más marca). Capacidades y modelos distintos son productos distintos.

| Caso | Qué pasa |
|---|---|
| Ya programado a mano, para cualquier fecha | Lo automático no lo elige |
| Publicado en los últimos 7 días, por cualquier canal | No se elige. Se consulta `telegram_publications` además de `scheduled_deals`, porque «Programar de nuevo» reutiliza la fila |
| El dueño lo programa a mano estando en cola | Se crea con normalidad y el candidato queda bloqueado |
| El dueño lo programa con la automática ya creada y sin enviar | La automática se libera en la misma transacción y manda la manual |
| El dueño lo programa mientras se está enviando | El envío termina y la manual se conserva: repetir a mano está permitido |
| Aparece una manual a <15 min de T | La automática vuelve a la cola |
| El chollo existe, activo o caducado, y pasaron los 7 días | Se reutiliza su ficha (`deal_id` de `ScheduleService.create`), con la misma URL y sus comentarios |

**Carrera**: `ScheduleService.create/update` y la reserva automática toman el mismo `pg_advisory_xact_lock`. Dentro del bloqueo se repiten las comprobaciones de duplicado y de hueco. Las llamadas a Amazon y a la IA se hacen **antes**, para no retenerlo.

**Automático cancelado** (sin stock, sube >10 % o cae bajo el mínimo): no deja borrador aparcado. Si el chollo era nuevo se borra; si era reutilizado, su ficha no se ha tocado y vuelve su programación anterior. No se avisa al dueño.

### 5.8 Campos de la web

| Campo | Origen |
|---|---|
| Título | Amazon, con el limpiador actual |
| Descripción corta y larga | IA con las reglas de estilo vigentes, solo con datos de Amazon |
| Categoría y subcategoría | Búsqueda de origen, confirmada por IA contra la lista real |
| Precio, anterior, % y ahorro | Amazon, comprobado al publicar |
| Imágenes | Amazon, enlazadas; sin subir nada a Storage |
| Marca, envío, caducidad | Amazon (`brand`, `shipping_type`, `dealDetails.endTime`) |
| Tienda, ASIN, gráfico de Keepa, autor | Amazon, ASIN, sí, perfil del dueño |
| Cupón | Vacío: la API no lo da y hoy tampoco se rellena |
| Enlace | `detailPageURL` con nuestra etiqueta |
| Texto de Telegram | `PostBuilder` con hashtag de la lista vigente |

**Diferencias visibles**: el enlace mide ~94 caracteres porque el corto `link.amazon/…` lo genera SiteStripe y no tiene API. El dueño recorta a mano la foto en ~21 de cada 25; aquí se recorta solo el margen blanco para la tarjeta, y en la web queda la foto original.

**Texto de la IA**: se rechaza si menciona precio, €, % o cifras que no estén en el título o las características. Se reintenta una vez; si vuelve a fallar, se pasa al siguiente candidato. Nunca se publica sin descripción ni con un texto de relleno.

### 5.9 Fallos y reinicios

| Situación | Comportamiento |
|---|---|
| Falla WhatsApp, Instagram o Facebook | Cada red tiene su cola y sus reintentos; Telegram, la web y las demás siguen |
| Telegram rechaza el post | No se activa en la web ni se avisa a las redes. El automático vuelve a la cola; al segundo rechazo se descarta |
| Error pasajero de Amazon (429, 5xx, red) | Lo automático vuelve a la cola. **Lo manual se reintenta hasta 30 min** en vez de quedar en error, como hoy |
| Reinicio antes de enviar | La fila sigue pendiente. Si la automática lleva >10 min de retraso, vuelve a la cola; la manual sale |
| Reinicio durante el envío | `claimed_at` se confirma **antes** de llamar a Telegram. A los 10 min se marca publicado «sin confirmar» y se activa en la web, pero **no se reenvía** a Telegram ni a redes. Cierra TD-56 |
| Dos schedulers a la vez | `SKIP LOCKED`, `claimed_at` y el bloqueo común evitan el doble envío |
| OpenAI caída | Se usan candidatos con texto ya preparado; si no quedan, se espera y cuenta como fallo |
| Sin candidatos válidos | Se espera. No es un fallo |

**Aviso único**: en marcha y dentro de la ventana, si pasan 90 min sin poder publicar **por fallos**, un `AdminAlert` con la causa. No se repite hasta que se recupere. El scheduler no puede avisar de su propia caída, así que la API vigila el latido: >30 min parado genera el aviso. Una cola vacía se ve en el panel, pero no avisa.

### 5.10 Topes por red

`DealPostPublished` gana `automatic: bool = False`. Cada red decide si acepta un automático: solo si las publicaciones de hoy (manuales incluidas) no superan `tope × fracción de la jornada`. Así se reparten y no se agotan a mediodía.

`WHATSAPP_AUTO_DAILY_TOTAL=30`, `FACEBOOK_AUTO_DAILY_TOTAL=30`, `INSTAGRAM_AUTO_DAILY_TOTAL=45`; `0` es sin tope. **Lo manual nunca se frena por estos topes**, así que el total puede superarlos si el dueño programa mucho a última hora. El límite global de WhatsApp (48) sigue igual. El canal principal y la web reciben todo.

### 5.11 Crecimiento

A 40 al día son ~1.200 fichas más al mes sobre 862 productos actuales. Los chollos automáticos caducados hace >30 días salen de la revisión diaria de precios y no generan avisos de reactivación. TD-41 (la revisión **manual** supera los 100 s de Cloudflare con ~900 productos) llegará antes; la revisión programada no se ve afectada.

Transferencia: los turnos gastan **8,6 MB/día** con 135 en cola y 64 publicados, y **2,4 MB/día** con 12 en cola y 12 publicados (medido el 2026-12-23 en local, un día simulado con 420 productos recientes). Aparte y calculado [C]: descubrimiento ~1,4 MB/día, tarjetas de las colas ~11 MB y revisión de precios ~5 MB. En total, **~26 MB/día en el peor caso**.

## 6. Decisiones menores tomadas

1. Las programaciones **manuales** siguen yendo al canal elegido, normalmente Admin, y se siguen reenviando a mano. El reenvío no pasa por el sistema y no cuenta para el ritmo; sí cuenta la publicación en Admin.
2. Los parámetros tienen valores por defecto en `core/config.py`: **el despliegue no necesita tocar `.env`**.
3. El módulo usa su propio cliente de OpenAI con `gpt-6-luna` y la clave que ya usa el blog. El proveedor del panel no cambia.
4. Solo Amazon. Awin y Tradedoubler quedan fuera.
5. Sin cupones, sin rembg y sin enlace corto.
6. Las alertas inmediatas dentro de la app no saltan con lo programado (ya pasa hoy); sí el resumen nocturno. No se cambia.
7. Al aprobarse se redacta el **ADR-029** con el enfoque C.

## 7. Plan de tareas

Cada tarea: test que falla → código mínimo → tests del módulo en verde → commit. La suite completa se pasa al cerrar cada bloque. Rutas relativas a `buenchollo-api/`, salvo las de la web.

### Bloque A — Base común (útil aunque nunca se encienda)

| # | Tarea | Archivos | Tests primero |
|---|---|---|---|
| 1 | `llm_client` admite `gpt-6-luna`: `max_completion_tokens`, sin `temperature`, `reasoning_effort` | `app/modules/ai/infrastructure/llm_client.py`, `tests/test_ai_llm_client.py` | Parámetros con luna; `gpt-4o` y OmniRoute sin cambios |
| 2 | Migración y modelos | `alembic/versions/20261222120000_deal_autopilot.py`, `deal_autopilot/domain/models.py`, `scheduled_deals/domain/models.py`, `core` (registro de modelos) | `test_autopilot_migration_integration.py`: sube, baja y vuelve a subir con datos; las filas actuales quedan `manual`; `test_migrations_rls.py` |
| 3 | Extraer `PostBuilder` sin cambiar la salida | `telegram/application/post_builder.py`, `publication_worker.py` | Texto, entidades y tarjeta idénticos a los de antes; con hashtag |
| 4 | `claimed_at`: reserva confirmada antes de enviar y recuperación sin reenvío | `publication_worker.py`, `scheduled_deals/infrastructure/repository.py`, `schedule_service.py` | Caída tras el envío no reenvía; una fila reservada no se edita ni se borra; dos workers, un envío (Postgres real) |
| 5 | Reintento ante error pasajero de Amazon | `publication_worker.py`, `products/infrastructure/amazon_client.py` | 429 → sigue pendiente; a los 30 min → error; sin stock → cancelado, como hoy |

### Bloque B — Reglas puras

| # | Tarea | Archivos | Tests primero |
|---|---|---|---|
| 6 | Verificación y puntuación | `domain/rules.py` | Tabla con cada límite de § 5.5, a ambos lados |
| 7 | Identidad de producto | `domain/identity.py` | Color y talla, iguales; 128/256 GB o modelo distinto, diferentes |
| 8 | Ritmo | `domain/rhythm.py` | 8:00, 23:55, 24:00, cambio de hora, 15↔30, manual a 10 y a 15 min, envío con 20 s de retraso |
| 9 | Variedad | `domain/selection.py` | Alterna familia y marca; con una sola familia, publica igualmente |
| 10 | Búsquedas | `domain/targets.py` | Slugs contra una lista fija de las categorías reales; sin duplicados. Al arrancar, un slug que no exista en la BD se omite y se registra |

### Bloque C — Descubrir y preparar

| # | Tarea | Archivos | Tests primero |
|---|---|---|---|
| 11 | Búsqueda en Amazon con espera, tope y corte por 429 | `infrastructure/amazon_search.py` | Respuestas grabadas; el 429 corta; tope persistido entre reinicios |
| 12 | Repositorio | `infrastructure/repository.py` | Postgres real: duplicado por ASIN, padre y título; 7 días justos; límite de filas y columnas estrechas |
| 13 | Ronda de descubrimiento | `application/discover.py` | Apagado no llama a Amazon; rota búsquedas; actualiza sin duplicar; marca desconocida fuera |
| 14 | Texto y categoría con IA | `application/copywriter.py` | Precio o cifra inventada → un reintento → descarte; categoría nula → descarte |
| 15 | Recorte del margen blanco | `telegram/application/deal_photo.py` (opción solo para automáticos) | Producto blanco sobre blanco no se come; foto sin margen queda igual |
| 16 | Turno en **prueba** | `application/prepare.py` | **No crea ninguna fila de chollo, programación o publicación, ni emite evento**; se niega si Admin = principal; tope de 10; el candidato sigue disponible |
| 17 | Turno en **marcha** | `application/prepare.py`, `schedule_service.py`, `scheduled_deals/api/router.py` | Crea la fila en T al canal principal con todos los campos; reutiliza ficha; carreras de § 5.7 con dos sesiones de Postgres |
| 18 | Tratamiento de `origin='auto'` en el worker | `publication_worker.py` | Manual cercana, modo apagado, precio peor y Telegram caído → vuelve a la cola o se descarta; sin borrador aparcado ni aviso |

### Bloque D — Redes, avisos y panel

| # | Tarea | Archivos | Tests primero |
|---|---|---|---|
| 19 | Topes por red | `core/events.py`, `core/config.py`, `{whatsapp,facebook,instagram}/application/subscriber.py` y sus repositorios | El automático se omite al llegar al ritmo; el manual entra siempre; una red llena no afecta a otra |
| 20 | Parada y latido | `application/health.py`, `scheduled_deals/application/overdue_watchdog.py`, `main.py` | Un aviso por incidente; cola vacía no avisa; se rearma al recuperarse |
| 21 | Jobs | `deals/application/scheduler.py`, `run_scheduler.py`, `tests/test_scheduler_builder.py` | Minutos 1-59/5 y 7,37; sin solapes; un fallo no tumba el scheduler |
| 22 | API de administración | `deal_autopilot/api/*`, `application/admin_service.py`, `main.py` | 401/403; modo inválido 422; requisitos ausentes 409; queda quién y cuándo |
| 23 | Panel, primero en móvil | `buenchollo-web`: `src/routes/admin.automatico.tsx`, `src/services/api/autopilot.ts`, enlace en el menú de administración, etiqueta «Auto» en `ScheduledDealsCalendar.tsx` | Vitest: tres estados, confirmación al pasar a marcha, errores; revisión a 375 y 1280 px |
| 24 | Freno al crecimiento | `catalog/infrastructure/repository.py`, `catalog/application/reactivation_notifier.py` | Auto caducado >30 días fuera; manual igual que hoy |
| 25 | Documentación | ADR-029, `docs/guides/PUBLICACION-AUTOMATICA.md`, `.env.example`, `10-technical-debt.md`, `PROJECT_STATUS.md`, Obsidian | `test_env_example.py` |

### Comprobación final antes de entregar

- Suite completa del backend con Postgres real, y de la web: tests, tipos y build.
- Entorno local de extremo a extremo con Telegram y redes simulados: día acelerado de 8:00 a 24:00 con programaciones manuales mezcladas. Se comprueba ritmo, hueco, repetidos y reinicio a mitad de envío.
- Revisión independiente. Puntos críticos: que la prueba no pueda llegar a público, doble envío y carreras.

## 8. Despliegue y vuelta atrás

**Solo cuando el coordinador lo encargue.** Procedimiento de `docs/project/08-deployment.md`.

1. CI en verde y copia de la BD.
2. Elegir un hueco sin publicación en los próximos 15 min.
3. `develop` → `main`; actualizar la copia del NAS (TD-31) y reiniciar API y scheduler. Alembic se aplica al arrancar.
4. Comprobar con el modo **apagado**: `/health`, versión de Alembic, las dos tareas nuevas en el log, cero llamadas nuevas a Amazon y **la siguiente programación manual sale bien**. El bloque A cambia el worker que ya usa el dueño: este es el paso más delicado.
5. **Prueba**: comprobar que los posts llegan a Admin y que `deals`, `scheduled_deals`, `telegram_publications` y las colas de redes no reciben filas suyas.
6. El dueño da el visto bueno y pasa a **en marcha**.
7. Primeras 48 h: publicados al día, motivos de descarte, candidatos listos, llamadas a Amazon, 429 de Amazon, transferencia y errores por red.

| Problema | Vuelta atrás |
|---|---|
| Chollos malos o ritmo excesivo | Modo apagado; surte efecto antes del siguiente envío |
| Una red da problemas | Bajar su tope en `.env` y reiniciar; el resto sigue |
| Falla la publicación manual | Revertir el merge en `main` y reiniciar. La migración se queda: el código anterior ignora las columnas nuevas porque tienen valor por defecto |
| Filas `auto` pendientes al revertir | Apagar primero y esperar un turno; si no, el código anterior las publicaría como normales |

## 9. Posibles conflictos con otros agentes

`Zambudio/recorte-productos-blancos` (PR #187) toca `blog_autopublish/*`, `docker-compose.yml`, `requirements.txt`, `scripts/blog_autopublish.py`, ADR-027 y la guía del blog. **Este plan no toca ninguno.** Coinciden:

| Archivo | Conflicto | Cómo evitarlo |
|---|---|---|
| `PROJECT_STATUS.md`, `docs/project/10-technical-debt.md` | Probable, de texto | Tarea 25 al final, tras traer `develop` |
| `docs/project/08-deployment.md` | Solo si se edita | No editarlo; usar la guía nueva |
| `deals/application/scheduler.py`, `core/config.py` | Posible: ahí están también el job y los ajustes del blog | Añadir bloques al final, sin reordenar |
| `ai/infrastructure/llm_client.py` | Bajo: el blog usa su propio cliente | Cambio limitado a la tarea 1 |
| `alembic/versions/` | Si otra rama crea una migración | Comprobar que hay una sola cabeza antes de fusionar |

Un reinicio del scheduler puede cortar una pasada del publicador del blog, que arranca en el minuto 40: no reiniciar entre los minutos 38 y 59, ni cerca de las 21:00, cuando sale el artículo.

## 10. Riesgos

| Riesgo | Estado | Mitigación |
|---|---|---|
| Bloqueo del WhatsApp no oficial al subir el volumen | Real, sin cifra conocida | Tope de 30/día, intervalo actual, ajustable |
| Amazon limita la credencial | Límite vigente desconocido | Tope de 600, corte por 429, cuota reservada para publicar |
| Oferta insuficiente para 32–64 al día con calidad | Sin demostrar | Ritmo de 30 min; no publicar antes que publicar malo; medir |
| `LIST_PRICE` inflado sin historial los primeros días | Comprobado: 77 % | Mínimo del 20 %, marca conocida, historial creciente |
| Regresión en la publicación manual | Bloque A toca el worker | Tests de equivalencia y comprobación en el paso 4 |
| Texto incorrecto de la IA sin revisión humana | Posible | Validación de cifras, solo datos de Amazon, descarte |
| Exceso de avisos para los seguidores (de ~20 a ~50 al día) | Sin medir | Vigilar bajas del canal; el ritmo es ajustable |
| Transferencia de Supabase | Hasta ~+26 MB/día; los turnos, medidos (§ 5.11) | Consultas estrechas; medir a las 24 h |

## 11. Pregunta para el dueño (no bloquea)

**¿Lo programado a mano debe ir también directo al canal principal?** Hoy va a Admin y se reenvía a mano. Propuesta: sí, cuando lo automático lleve unos días bien. Basta con cambiar el canal por defecto del formulario. Mientras no responda, sigue igual.
