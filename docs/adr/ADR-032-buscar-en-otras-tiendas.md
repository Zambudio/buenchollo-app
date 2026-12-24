# ADR-032: Buscar en otras tiendas (Amazon y tiendas de Awin)

- **Estado:** aceptada (2026-12-23). Tiendas de Awin hoy: Coolmod, Samsung y Carrefour (las dos últimas, desde la #221)
- **Relacionadas:** [ADR-019](ADR-019-redes-afiliacion-awin-tradedoubler.md), [ADR-028](ADR-028-presupuesto-transferencia-supabase.md),
  [ADR-029](ADR-029-publicacion-automatica-chollos.md), [ADR-030](ADR-030-buscador-tolerante.md)
- **Diseño:** [`2026-12-23-otras-tiendas-design.md`](../superpowers/specs/2026-12-23-otras-tiendas-design.md)

## Contexto

Quien busca algo que no tenemos se va con las manos vacías. Amazon (Creators API) y el catálogo de Coolmod (Awin) ya están integrados y no
cuestan dinero, pero la cuota de Amazon la comparten la publicación automática, el blog y lo manual.

## Opciones

1. **Comparador de pago para todas las tiendas.** Más cobertura, pero necesita cuenta y gasto: fase 3, pendiente del propietario.
2. **Consultar Amazon en cada búsqueda.** Agotaría la cuota con robots y visitas que no lo han pedido.
3. **Consultar solo al pulsar, con lo que ya tenemos.**

## Decisión

Opción 3, en el módulo `store_search`, con un puerto por tienda (`StoreSource`). Una tienda nueva es otra clase en `factory.py`.

- **Solo a petición:** botón en `/explorar` y `POST`, sin enlace que un robot pueda seguir. El servidor valida el texto.
- **Amazon va en su bloque**, con su hora, el aviso de que puede cambiar y nuestro tag. Una llamada trae nuevo y usado. El resto de tiendas va
  en otra lista por precio, con la hora real de cada artículo.
- **Coincidencia prudente:** las reglas del ADR-030 más versiones (Ti, Pro, Ultra…), accesorios, fundas y equipos que contienen la pieza.
  Ante la duda, el artículo no sale. La consola va antes que sus juegos y mandos, que por precio la taparían, pero solo si se
  busca ella o su marca.
- **El producto, antes que sus recambios:** en las búsquedas genéricas («lavadora», «macbook air») va primero lo que empieza por lo buscado, o
  por la marca si está en esa categoría (`is_main_product`). No se quita nada, solo cambia el orden. No se aplica con números («rtx 5070») ni
  a quien busca un accesorio («funda ipad»). En un marketplace (`restrictions.marketplace`) la categoría la elige cada vendedor y sola no basta.
  Si solo se busca una marca, va delante lo suyo, por precio. «TV», «Smart TV» y «Televisor» cuentan como la misma palabra.
- **Sin terminar de mirar no se niega:** si se agotan las lecturas sin encontrar nada, la tienda responde `incomplete` y la pantalla dice que no
  se han podido revisar todos los artículos parecidos, no que no lo tiene.
- **Tiendas por confirmar:** las de `STORE_SEARCH_UNCONFIRMED_ADVERTISERS` llevan en cada artículo «Disponibilidad y envío por confirmar en la
  tienda», nunca «Disponible». Por defecto, solo Carrefour: su catálogo siempre dice que hay y no indica el envío.
- **Estado del producto:** Amazon da por nuevos muchos reacondicionados (`condition.value = New`) y solo lo dice el título. Se detecta ahí y se
  enseña como «Reacondicionado». Al unir colores se conservan el nuevo y el usado más baratos.
- **Envío:** si el catálogo dice que se paga aparte, se enseña y cuenta para ordenar. «Gratis» solo si pone 0; si no pone nada, «Envío no indicado».
- **«No lo tenemos»** solo se dice sin filtros y si nuestra búsqueda ha respondido bien.
- **Estado en PostgreSQL**, porque la API tiene 2 procesos y el scheduler es otro: turno común de llamadas, tope diario y caché de Amazon.
- **Clics:** el servidor firma cada enlace que genera y solo cuenta los suyos. No redirige, así que no hay redirección abierta.

### Topes

| Tope | Valor | Motivo |
|---|---|---|
| Búsquedas en Amazon al día | 150 | La cuota inicial es de 8.640 al día y luego depende de las ventas; la publicación automática gasta hasta 600 |
| Ritmo | 1 llamada cada 1,1 s entre todos los procesos | Amazon admite 1 por segundo |
| Prioridad | Lo que publica espera turno; el buscador solo pasa si está libre | Una búsqueda nunca retrasa una publicación |
| Tras un 429 | De 10 a 120 min sin buscar | También se para mientras espera la publicación automática |
| Por IP | 6 al minuto y 40 al día | Por proceso de la API, como el resto de límites |
| Caché de Amazon | 1 h; se vacía cada noche | Lo que su licencia permite para precios. Se guarda el enlace a la foto, nunca la foto |
| Caché de los catálogos | 15 min y 200 búsquedas por tienda, en memoria de cada proceso | Repetir una búsqueda no vuelve a leer la base. No guarda fallos y cada precio conserva su hora. La de Amazon es otra, en PostgreSQL |
| Consultas a los catálogos | 2 a la vez por proceso, entre todos | La web comparte pocas conexiones; las demás esperan |
| Lecturas por búsqueda y catálogo | 10 de 200 artículos (otras 10 para la consola o el producto; el doble si se corrige una errata) | Miles de artículos que no valen no ocupan la base de datos |
| Catálogo de Awin | 72 h | Más viejo, la tienda sale como no disponible |
| Clics | Por tienda y día, 25 meses | Sin IP, cuenta ni producto |

### Apagado

`STORE_SEARCH_ENABLED=false` en el `.env` y reiniciar la API: el botón desaparece. `STORE_SEARCH_AMAZON_DAILY_LIMIT=0` quita solo Amazon.
`AMAZON_PACE_ENABLED=false` quita el turno común.

## Consecuencias

- Las publicaciones, el blog y lo manual piden turno antes de llamar a Amazon: poco más de un segundo como mucho en uso normal. Si la base de
  datos falla, llaman igualmente.
- Los precios de Coolmod tienen entre 1 y 2 días: la pantalla lo dice. Consultar en directo exigiría otra vía.
- Solo salen tiendas de Awin incluidas en `STORE_SEARCH_AWIN_ADVERTISERS`, tras comprobar que su programa admite comparadores.
- El navegador carga las fotos desde los servidores de Amazon, sin enviar la página de origen. La política de privacidad lo explica.
- El catálogo se lee de 200 en 200 filas hasta reunir 12 artículos válidos o llegar al tope: lo más barato suelen ser fundas. Límites conocidos, en TD-99.
- Un programa con `supports_import=false` guarda solo lo necesario para comparar. Carrefour ocupa así 117 MB fijos en vez de 204.
- Cada catálogo se mide antes de activarlo (runbook, § 9 bis). Al importar, la capacidad que Samsung da aparte pasa al título, y la
  categoría es la ruta de la propia tienda. No salen los artículos cuyo enlace lleva a la portada (seguros y lotes retirados).
- La migración calcula `affiliate_feed_products.search_text` y bloquea esa tabla 1-2 s con 13.600 filas. El código anterior funciona con el
  esquema nuevo.

Clics del último mes (solo lectura):

```sql
SELECT store, sum(clicks) FROM store_search_clicks WHERE click_date >= current_date - 30 GROUP BY store ORDER BY 2 DESC;
```
