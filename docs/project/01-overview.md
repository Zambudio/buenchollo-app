# 🌅 01 · Overview

> **TL;DR** · BuenCholloTech es una plataforma web tipo comunidad
> para chollos tecnológicos. Web + Telegram + alertas in-app, todo
> alimentado por curación humana del admin con autocomplete IA desde
> Amazon, y por chollos que proponen los usuarios y el admin modera.

---

## 🎯 ¿Qué es BuenCholloTech?

Plataforma web para **publicar, gestionar y automatizar chollos
tecnológicos** (electrónica, gadgets, periféricos). Más que un
agregador: el admin curado decide qué se publica, los usuarios votan
y comentan, y el sistema notifica vía **alertas personalizadas** y un
**canal de Telegram**.

---

## 🔥 ¿Qué problema resuelve?

```
┌─────────────────────────────────────────────────┐
│  Las ofertas tech buenas viven dispersas        │
│  (Amazon, foros, canales cerrados)              │
│  y se pierden antes de que un usuario           │
│  interesado las vea.                            │
└─────────────────────────────────────────────────┘
                       │
                       ▼
┌─────────────────────────────────────────────────┐
│  BuenCholloTech centraliza:                     │
│                                                 │
│  ✅ Curación humana del admin                   │
│  ✅ Descubrimiento por categorías y búsqueda    │
│  ✅ Alertas por keyword/categoría/precio        │
│  ✅ Publicación automatizada en Telegram con IA │
│  ✅ Histórico de precios con gráfica Keepa      │
└─────────────────────────────────────────────────┘
```

---

## 🧱 Módulos principales

### 🐍 Backend

| Módulo | Responsabilidad |
|---|---|
| 🛒 `deals` | CRUD de chollos, votos, click tracking, búsqueda y feed |
| 💬 `comments` | Comentarios anidados con votación + ownership check |
| 🔔 `alerts` | Alertas por keyword/categoría/precio. AlertMatcher cruza cada chollo nuevo |
| 📬 `notifications` | Bandeja in-app + badge en el header |
| 🤖 `ai` | Motor de IA desacoplado (OmniRoute/OpenCode/modelos gratuitos), fallback multi-modelo y base para Chatbot web |
| 📊 `analytics` | Analítica first-party, atribución por sesión, contador de blog y exclusión de dispositivo |
| 📝 `blog` / `blog_comments` | Artículos, categorías editoriales, votos y comentarios del blog |
| 🗂️ `blog_autopublish` | Publicador automático del blog desde Drive: Amazon, quitafondos `buenchollo-rembg`, portada fotográfica (generada con IA si falta) y programación a las 21:00 ([ADR-027](../adr/ADR-027-publicador-automatico-blog.md), [`BLOG-AUTOPUBLICADOR.md`](../guides/BLOG-AUTOPUBLICADOR.md)) |
| 🎯 `deal_autopilot` | Publicación automática de chollos de Amazon: búsqueda, filtros, cola y ritmo; se instala apagada ([ADR-029](../adr/ADR-029-publicacion-automatica-chollos.md)) |
| 📦 `products` | Preview de URL Amazon (extracción ASIN + enriquecimiento IA con copywriting y categorías) |
| 🛒 `store_search` | «Buscar en otras tiendas»: Amazon y catálogo de Awin al pulsar un botón en `/explorar` ([ADR-032](../adr/ADR-032-buscar-en-otras-tiendas.md)) |
| ✈️ `telegram` | Publicación al canal con formato emoji premium, hashtags IA y programación de deals; versión para el Canal de WhatsApp (copia al canal Admin solo si no sale sola en el Canal) |
| 📸 `instagram` | Publicación automática en el feed de Instagram: cola y job del scheduler ([ADR-022](../adr/ADR-022-publicacion-instagram.md)) |
| 💬 `whatsapp` | Publicación automática en el Canal de WhatsApp vía `whatsapp-gateway`, con ritmo ([ADR-024](../adr/ADR-024-publicacion-canal-whatsapp.md)) |
| 👍 `facebook` | Publicación automática en la página de Facebook: cola y job del scheduler, activa desde el 2026-11-26 ([ADR-025](../adr/ADR-025-publicacion-pagina-facebook.md), [`FACEBOOK.md`](../guides/FACEBOOK.md)) |
| 🗓️ `scheduled_deals` | Cola y calendario de publicaciones web/Telegram, con edición previa integral |
| ⏱️ `scheduled_tasks` | Motor registrable de mantenimiento y revisión periódica de precios |
| 🏷️ `categories` | Catálogo maestro (admin), resumen agregado `/categories/overview`, portadas persistentes e intros SEO ([ADR-026](../adr/ADR-026-categorias-pasillos.md)) |
| 🏪 `stores` | Catálogo maestro (admin) |
| 👤 `users` | Perfil, roles, stats |
| 🙋 `submissions` | Chollos de usuarios: comprobar enlace, propuesta, ingesta de imágenes y cola de moderación admin ([ADR-015](../adr/ADR-015-ingesta-imagenes-backend.md), [ADR-016](../adr/ADR-016-propuestas-comunidad-y-afiliados.md)) |
| 🗃️ `catalog` | Catálogo permanente (productos y listings por tienda), reglas de oferta e histórico de precios ([ADR-017](../adr/ADR-017-catalogo-permanente.md)); los tops de ADR-018 se retiraron (ADR-026) |
| 🔗 `affiliates` | Canonicalización de URL, reescritores de afiliado y redes Awin/Tradedoubler: registro de programas, feeds e importación al editor ([ADR-019](../adr/ADR-019-redes-afiliacion-awin-tradedoubler.md)) |
| ✉️ `emails` | SMTP, plantillas Jinja, bienvenida y resumen nocturno de alertas |

---

## 👥 Roles de usuario

```
┌──────────────┐        ┌──────────────┐        ┌──────────────┐
│  👤 Anónimo  │        │ 🔑 Registrado│        │ 🛠️ Admin     │
│              │        │              │        │              │
│ Ver feed     │   →    │  + votar     │   →    │  + CRUD      │
│ Ver detalle  │ login  │  + comentar  │  rol   │  + IA copy   │
│ Buscar       │ Google │  + favoritos │  admin │  + Telegram  │
│              │        │  + alertas   │        │  + audit log │
│              │        │  + proponer  │        │  + moderar   │
└──────────────┘        └──────────────┘        └──────────────┘
```

---

## 🔄 Flujo general

```
1. 👤  Anónimo llega a /                              [home con feed]
        │
        ▼
2. 👆  Click en card → /chollo/{slug}                 [detalle]
        │
        ▼
3. 🔐  Login Google                                   [Supabase OAuth]
        │
        ▼
4. 🔔  Usuario crea alerta · vota · comenta · favorito
        │
        ▼
5. 🛠️  Admin pega URL Amazon/link.amazon → autocomplete + IA [/admin/chollos]
        │
        ├─ 🎯 AlertMatcher dispara notificaciones
        ├─ 📋 admin_audit_log registra la acción
        └─ ✈️ Publicación opcional a Telegram
        │
        ▼
6. ⏰  Scheduler dedicado                            [contenedor propio]
        ├─ Marca chollos expirados
        ├─ Publica programados en web/Telegram
        ├─ Ejecuta revisión periódica de precios
        └─ Aplica retención de analítica

7. 🙋  Usuario registrado propone un chollo         [/publicar]
        │
        ├─ check-link: ASIN, duplicado, prefill Amazon y tag propio
        ├─ imágenes subidas/pegadas/importadas → WebP en Storage
        ▼
   Admin revisa en /admin/propuestas → aprueba (se crea el chollo
   con autor visible) o rechaza con motivo; el autor recibe correo
   y notificación. Sus chollos: /mis-chollos

8. 📊  Analítica first-party                         [/admin/analitica]
        ├─ Atribuye buscadores, Telegram, referencias y directo
        ├─ Cuenta lecturas únicas del blog
        └─ Permite excluir el navegador del administrador
```

---

## 🏗️ Pirámide del sistema

```
┌────────────────────────────────────────────────────────────┐
│  ⚛️ buenchollo-web                                          │
│  React 19 + TS strict + TanStack Router/Query              │
└──────────────────────────┬─────────────────────────────────┘
                           │  🔒 HTTPS · JWT en Authorization
                           ▼
┌────────────────────────────────────────────────────────────┐
│  🐍 buenchollo-api                                          │
│  FastAPI · Clean Architecture pragmática                   │
└──┬───────────┬───────────┬───────────┬─────────────┬───────┘
   ▼           ▼           ▼           ▼             ▼
┌──────┐  ┌────────┐  ┌────────┐  ┌────────┐   ┌──────────┐
│  🔐  │  │  💾    │  │  📦    │  │  🤖    │   │  ✈️      │
│Supab.│  │Supab.  │  │Amazon  │  │OpenAI  │   │Telegram  │
│Auth  │  │ DB+RLS │  │Creators│  │ GPT-6  │   │  Bot     │
└──────┘  └────────┘  └────────┘  └────────┘   └──────────┘
```

Más detalle en [`03 · Estructura del proyecto`](03-project-structure.md).

---

## 📚 Documentos hermanos

- [02 · Instalación y setup](02-installation-and-setup.md)
- [03 · Estructura del proyecto](03-project-structure.md)
- [04 · Configuración (env vars)](04-configuration.md)
- [05 · Flujo de desarrollo](05-development-workflow.md)
- [06 · Testing y calidad](06-testing-and-quality.md)
- [07 · Seguridad](07-security.md)
- [08 · Despliegue](08-deployment.md)
- [09 · Troubleshooting](09-troubleshooting.md)
- [10 · Deuda técnica](10-technical-debt.md)
- [11 · Estado actual verificado](11-current-state.md)
- [12 · Auditoría técnica 2026-11](12-auditoria-tecnica-2026-11.md)
- [13 · SEO y búsqueda con IA](13-seo.md)

---

<p align="center">
  <a href="00-index.md">← Índice</a> ·
  <a href="02-installation-and-setup.md">Siguiente: Instalación y setup →</a>
</p>
