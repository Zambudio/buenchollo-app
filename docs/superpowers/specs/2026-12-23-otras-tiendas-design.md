# Buscar en otras tiendas (fase 2 del comparador)

Decisión y motivos: [ADR-032](../../adr/ADR-032-buscar-en-otras-tiendas.md). Base: prueba previa del 2026-12-22.

## Qué ve el usuario

En `/explorar?q=…`, después de buscar en nuestro catálogo: botón destacado «Buscar en otras tiendas» si no hay resultados; enlace discreto
al final si los hay. Solo se consulta al pulsar (`POST`, sin enlace rastreable). Dos bloques separados: Amazon y «Otras tiendas» por precio.

## Piezas

`app/modules/store_search/`

| Capa | Fichero | Qué hace |
|---|---|---|
| domain | `query.py` | Valida el texto (longitud, algo que buscar, sin datos personales) |
| domain | `matching.py` | ¿Este artículo es lo que se busca? Reglas de la fase 1 más variantes, accesorios y equipos |
| domain | `ports.py` | `StoreSource`: el puerto común; cada tienda devuelve `StoreResult` y nunca lanza |
| domain | `click_token.py` | Firma y comprueba los enlaces que genera el servidor |
| application | `search.py` | Pregunta a las tiendas a la vez, con plazo, y ordena |
| application | `amazon_source.py` | Caché → unión de peticiones → tope y ritmo → llamada |
| infrastructure | `awin_source.py`, `amazon_client.py`, `repository.py` | Catálogo de Awin, Creators API y tablas |

`products/infrastructure/amazon_pace.py`: turno común de llamadas a Amazon entre procesos.

**Fase 3**: un proveedor nuevo es otra clase que cumple `StoreSource`, añadida en `factory.py`. No hay nada más preparado.

## Datos

- `amazon_api_state` (una fila): próximo turno libre, llamadas del buscador hoy y espera tras un 429.
- `store_search_cache`: respuesta ya filtrada por texto, 1 h como máximo. Enlace a la foto, nunca la foto. Fuera de las copias.
- `store_search_clicks`: día, tienda y número de clics. 25 meses.
- `affiliate_feed_products.search_text`: columna calculada, como en `deals`.

## Contrato

- `GET /v1/store-search/status` → `{enabled}`.
- `POST /v1/store-search` `{query}` → `amazon {status, checked_at, offers[]}`, `stores [{key, name, status, updated_at}]`, `offers[]`.
  Los de Amazon llevan `refurbished`; los de las demás tiendas, su propio `updated_at`.
  Estados: `ok`, `empty`, `limit`, `unavailable`. 400 texto no válido, 429 límite por IP, 503 apagado.
- `POST /v1/store-search/click` `{store, url, token}` → 204. No redirige: el enlace va directo a la tienda.
