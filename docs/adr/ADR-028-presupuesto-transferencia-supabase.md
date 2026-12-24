# ADR-028: Presupuesto de transferencia (egress) de Supabase

- **Estado:** aceptada (2026-12-13)
- **Relacionadas:** [ADR-022](ADR-022-publicacion-instagram.md), [ADR-024](ADR-024-publicacion-canal-whatsapp.md),
  [ADR-025](ADR-025-publicacion-pagina-facebook.md) (colas de redes), [ADR-027](ADR-027-publicador-automatico-blog.md)
  (imágenes del blog), [`BACKUP-RESTORE.md`](../guides/BACKUP-RESTORE.md)

## Contexto

En diciembre de 2026 Supabase avisó de que la organización había superado los 5 GB de transferencia del plan gratuito.
Hay margen hasta el **12 de enero de 2027**; después aplican la política de uso justo (proyectos en pausa, BD en solo
lectura o 402 en la API). El periodo de gracia no se repite. No se va a pagar el plan Pro.

La cuota es **de la organización**, así que la comparten este proyecto y Chollorreria. Estimación hecha con
`pg_stat_statements`, el tamaño de las filas y los logs (el dato exacto está en el panel de uso de Supabase):

| Origen | Consumo aproximado |
|---|---|
| Chollorreria: cola y publicados de hoy completos cada minuto | ~2,5 GB en 9 días |
| Imágenes de Storage: PNG del blog de hasta 1,9 MB, sobre todo bots | ~50 MB/día |
| `pg_dump` diario; 33 de sus ~43 MB eran `affiliate_feed_products` | ~43 MB/día |
| ~5.600 conexiones al día al pooler, unas 2.900 de las colas de redes | sin medir |
| Web y API | ~35 MB/día |

## Opciones

1. **Plan Pro** (~35 $/mes con los dos proyectos). Descartada por coste.
2. **Mover la base de datos al NAS.** Quita el límite, pero la disponibilidad y las copias pasan a depender del NAS, y
   Auth y Storage seguirían en Supabase. Queda como plan B si se vuelve a superar la cuota.
3. **Gastar menos.**

## Decisión

Opción 3:

- **Copia de seguridad** cada 3 días en vez de diaria, sin los datos de `affiliate_feed_products` (se redescargan de
  Awin) y sin copia extra en cada reinicio. 30 días de retención. Se mantiene porque el plan gratuito de Supabase no
  hace copias: esta es la única.
- **Colas de redes** (Instagram, Facebook, WhatsApp) cada 5 min en vez de cada 1-2, desfasadas 2-4 min de las
  programaciones, que son las que las llenan. Un test impide registrar un job con pasos de menos de 5 min.
- **Imágenes**: WebP y caché de un año en todo lo que se sube (el navegador las reduce antes; `compress-image.ts`) y en
  las fotos de producto del publicador del blog. Lo ya subido se convirtió con un script de un solo uso (ya borrado; está en el
  historial de Git), que reescribe cada objeto en su misma ruta: ninguna URL cambia. `deal-images` sigue en JPEG porque Telegram e
  Instagram usan esas fotos.
- **«Buscar en otras tiendas»** (2026-12-24): los resultados de los catálogos se guardan 15 min en memoria
  ([ADR-032](ADR-032-buscar-en-otras-tiendas.md)). Falta medir el gasto real antes del 12 de enero de 2027.
- **Chollorreria**: su ADR-012.

## Reglas para lo nuevo

- Una tarea periódica pide solo las columnas que usa, nunca filas enteras «por si acaso».
- Si solo hacen falta totales, se calculan en SQL.
- Toda imagen se sube comprimida y con `cache-control` de un año (los nombres son únicos).
- Antes de bajar de 5 min el paso de un job, calcular qué gasta al mes.

## Consecuencias

- RPO de hasta 3 días (antes 24 h). Antes de una migración se hace una copia a mano.
- Un chollo tarda hasta 5 min más en salir en redes tras Telegram.
- Los objetos convertidos conservan el nombre `.png`, pero se sirven como `image/webp`. Los originales están en
  `buenchollo-api/backups/storage-originales-20261213/` en el NAS.
- Hay que mirar el panel de uso de Supabase unos días después y antes del 12 de enero de 2027 (TD-74).
