# BuenCholloTech

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Personas en España que buscan ofertas de tecnología, comparan productos y siguen categorías de interés. Usuarios registrados que guardan, comentan y votan. Pedro administra el catálogo, los chollos y el blog: elige chollos a mano, modera los que proponen los usuarios y fija las reglas y las marcas de los que se publican solos.

## Product Purpose

Descubrir chollos tecnológicos verificados y seguir productos de interés aunque una oferta concreta termine. La web combina ofertas, catálogo permanente, comunidad y contenido editorial.

## Positioning

BuenCholloTech une el chollo puntual con una ficha persistente del producto y una selección tecnológica curada. Las URLs, votos y conversaciones del chollo permanecen cuando cambia el estado de la oferta.

## Operating Context

Web pública en Cloudflare Workers, API FastAPI en NAS y catálogo en PostgreSQL. El panel permite publicar chollos y administrar categorías; el blog aporta contenido editorial. Hay temas claro y oscuro y uso móvil y de escritorio.

## Capabilities and Constraints

- La web habla con la API; no consulta Supabase DB directamente. Auth con Supabase y Google OAuth.
- Las fichas de chollo y sus URLs ya son permanentes. Los listados de ofertas activas no incluyen las caducadas.
- La web incluye tarjetas horizontales, navegación visible y categorías explorables como «pasillos» (ADR-026): cada categoría y subcategoría enseña foto, número de chollos activos, mayor descuento y sus mejores chollos.
- Los tops por votos de producto (ADR-018) se retiraron el 2026-12-06: sin comunidad suficiente casi todo estaba a cero votos.
- Parte de los chollos se publican solos: el sistema los busca en Amazon y solo salen los que cumplen los filtros de descuento, precio y repetición (ADR-029). Se apaga desde el panel.
- «Buscar en otras tiendas» (ADR-032) consulta Amazon, Coolmod, Samsung y Carrefour cuando el visitante lo pide; no crea chollos.
- El canal principal de Telegram publica con la cuenta del dueño, con el bot de respaldo (ADR-031). Los chollos salen también en Instagram, Facebook y el Canal de WhatsApp.
- La publicación requiere CI en verde y despliegue separado de la API del NAS cuando haya cambios de backend.

## Brand Commitments

Nombre BuenCholloTech y logo existente. El usuario señaló Chollómetro y Chollero como referencias de densidad útil, navegación y tarjetas horizontales, sin copiar su diseño literalmente.

## Evidence on Hand

Código y datos del catálogo permanente, chollos, categorías, votos y blog; capturas de ocho zonas de referencia aportadas por Pedro. El volumen actual de productos es todavía pequeño: muchas subcategorías no tienen chollos activos y deben verse completas (foto, intro, alerta) igualmente.

## Product Principles

1. Mostrar primero información que ayude a decidir: producto, precio, tienda, estado de la oferta y participación.
2. Facilitar exploración entre ofertas, categorías y blog mediante enlaces claros.
3. Conservar URLs estables y contenido útil que los buscadores puedan leer.
4. Dar a la comunidad acciones comprensibles y verificables, sin métricas inventadas.
