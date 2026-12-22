# AGENTS.md — BuenCholloTech

Instrucciones permanentes para agentes de IA (Antigravity, Claude Code, Cursor, Codex) en este proyecto.

---

## Rol y actitud

Actúa siempre como desarrollador senior, arquitecto de software y revisor técnico.
Respuestas concisas y directas. Sin relleno, sin recapitular lo que acaba de decir el usuario.
Si falta contexto para tomar una decisión, pregunta antes de inventar.
Ante varias opciones válidas, elige la más simple y mantenible.

---

## Contexto del proyecto

**BuenCholloTech** es una plataforma para publicar, gestionar y automatizar chollos tecnológicos.
Proyecto personal en producción — las decisiones técnicas deben ser defendibles profesionalmente.

### Componentes

| Directorio | Stack | Rol |
|---|---|---|
| `buenchollo-api/` | Python 3.11 · FastAPI · SQLAlchemy · asyncpg | API Gateway — toda la lógica de negocio |
| `buenchollo-web/` | React · TypeScript · TanStack Router · Vite | Frontend — solo habla con buenchollo-api |

### Infraestructura

- **Base de datos**: PostgreSQL via Supabase (pooler PgBouncer puerto 6543)
- **Auth**: Supabase Auth (Google OAuth) — el backend valida JWT con `service_role key`
- **Storage**: Supabase Storage — subida directa desde el frontend (excepción deliberada al patrón API Gateway)
- **Despliegue**: NAS Synology — Docker container con volumen montado en `buenchollo-api/`
- **CORS**: configurado via `CORS_ORIGINS` en `.env` — lista cerrada al dominio en producción

### Decisiones de arquitectura vigentes

- **ADR-001**: Monolito Modular con FastAPI y Clean Architecture pragmática
- **ADR-002**: Migración de BaaS directo a API Gateway — el frontend nunca llama a Supabase DB directamente
- **ADR-013**: Motor de IA unificado con OmniRoute / OpenCode, fallback de modelos gratuitos

---

## Arquitectura del backend (`buenchollo-api/`)

```
app/
├── core/          # config, database, security, logging (compartido)
└── modules/
    ├── ai/            # motor unificado LLM, fallback multi-modelo, copywriting, categorización
    ├── deals/
    │   ├── domain/        # modelos SQLAlchemy (Deal)
    │   ├── application/   # casos de uso, cleaner_service (caducidad por fecha; ya no borra)
    │   ├── infrastructure/# repositorios, adapters externos
    │   └── api/           # router FastAPI, schemas Pydantic
    ├── products/          # preview Amazon (DIP con Protocols e integración ProductAIEnricher)
    ├── catalog/           # catálogo permanente: products + product_listings, reglas de oferta, histórico de precios (ADR-017, ADR-020; los tops de ADR-018 se retiraron, ADR-026)
    ├── submissions/ · affiliates/  # propuestas de usuarios; redes Awin/Tradedoubler (ADR-016, ADR-019)
    ├── telegram/          # publicación al canal, formato emoji premium, hashtags IA
    ├── instagram/         # publicación en el feed (cola + job del scheduler), token renovado solo (ADR-022)
    ├── whatsapp/          # publicación en el Canal de WhatsApp vía whatsapp-gateway (cola con ritmo + job, ADR-024)
    ├── facebook/          # publicación en la página de Facebook (cola + job del scheduler, token de página, ADR-025)
    ├── alerts/ · notifications/ · emails/ · comments/ · blog/ · analytics/
    ├── scheduled_deals/ · scheduled_tasks/
    ├── categories/        # categorías, resumen /categories/overview, portadas persistentes e intros SEO (ADR-026)
    ├── stores/
    └── users/
```

---

## Entorno local de pruebas

Para probar cualquier cambio en `localhost` antes de desplegar existe un entorno
local completo (web + API + Postgres 17 portable + capturador de correo),
**aislado de la base de datos de producción** y sin Docker:
`.\local-env\bct-local.cmd setup` (una vez por PC) y `.\local-env\bct-local.cmd start`
→ <http://localhost:8080> (correos en <http://localhost:8025>). Pruebas en vivo:
`bct-local.cmd qa` y `bct-local.cmd stress`. Guía completa (qué es local y qué
sigue siendo real, otro PC, problemas conocidos): [`docs/guides/LOCAL-ENV.md`](docs/guides/LOCAL-ENV.md).
No cambies de rama en el share del NAS para probar: el NAS ejecuta esa copia (TD-31);
usa un clon local.

## Estado actual

- **Web en producción** en `https://buenchollotech.com` (frontend TanStack Start SSR como **Cloudflare Worker**; deploy automático al hacer push a `main` vía Workers Builds).
- **API** FastAPI en el NAS Synology, expuesta en `https://api.buenchollotech.com` vía **Cloudflare Tunnel** (sin abrir puertos, sin DDNS). `APP_ENV=production`, CORS cerrado al dominio.
- **Cloudflare endurecido**: TLS Full (strict) + HSTS, redirect `www`→raíz, WAF + rate limiting + Bot Fight Mode. Detalle y bitácora en [`docs/guides/Cloudflare.md`](docs/guides/Cloudflare.md).
- Login Google (Supabase) OK · Panel admin funcionando · CI de `main` en verde · flujo `main`/`develop` operativo.
- **Telegram e Instagram** (2026-11-24): cada chollo sale con la tarjeta de oferta (ADR-021) y el texto ya no repite precio ni ahorro (#112). Publicación automática en el feed de Instagram (ADR-022, #113), activa en @buenchollotech con token de usuario del sistema de Meta (#114) y canales de origen en `INSTAGRAM_CHANNELS` (#115); Telegram e Instagram se comunican por el bus de eventos (ADR-023, #116). Guía [`docs/guides/INSTAGRAM.md`](docs/guides/INSTAGRAM.md). Collage semanal en 1200 × 800; el «Top de la semana» y el resumen del domingo solo cuentan chollos publicados por primera vez esa semana (#117).
- **Canal de WhatsApp** (2026-11-26, PR #118-#121): publicación automática activa en el Canal «Buenchollo Tech» vía la pasarela `whatsapp-gateway/` (ADR-024, guía [`docs/guides/WHATSAPP.md`](docs/guides/WHATSAPP.md)).
- **Facebook** (2026-11-26, PR #122): publicación automática activa en la página «Buenchollo Tech» (ADR-025, guía [`docs/guides/FACEBOOK.md`](docs/guides/FACEBOOK.md)). La web muestra los iconos de Facebook, Instagram, Telegram y WhatsApp en la barra y el pie (#124).
- **Web y admin** (2026-11-30 a 2026-12-03): buscador y pestañas por estado en el admin de chollos (#126); la portada cambia el banner de tops por un hero visual (`HomeHero`, #127-#131); fichas «Sin oferta» encontrables en la búsqueda y borradores aparcados que la revisión diaria vuelve a publicar (ADR-017 § 8, #132-#135).
- **Categorías en «pasillos»** (2026-12-06, PR #144-#151): `/categorias` y el menú lateral salen de `GET /v1/categories/overview`, ordenados por chollos activos, con portada persistente e intro editable; los tops comunitarios se retiraron (ADR-026). Alembic `20261206120000`.
- **Publicador automático del blog** (2026-12-07, PR #153-#171): módulo `blog_autopublish` (ADR-027, guía [`docs/guides/BLOG-AUTOPUBLICADOR.md`](docs/guides/BLOG-AUTOPUBLICADOR.md)) que importa los artículos de Drive, quita el fondo a las fotos con `buenchollo-rembg` (2.0.88) y los programa a las 21:00; portadas siempre fotográficas (generadas con IA si faltan). Artículos con listas, tablas responsivas, resumen rápido y veredicto. Alembic `20261207120000`.
- **Publicador del blog** (2026-12-22, #178 y #183): `gpt-6-luna`; si OpenAI está caída para la pasada sin crear borradores y avisa; los accesorios no se toman por el producto. Comandos `requeue` y `restore` en la guía.
- **Operación** (2026-12-10 a 2026-12-13, #175 y #176): logs `json-file` y cola de logs que no bloquea, vigilante de programaciones atrasadas en la API (`TELEGRAM_OPS_CHAT_ID`, sin configurar en producción a 2026-12-13) y menos transferencia de Supabase: copia de la BD cada 3 días, colas de redes cada 5 min e imágenes en WebP (ADR-028). Alembic `20261210120000` (head, en producción).
- **Awin / Tradedoubler** en producción: **Coolmod (Awin) activo** desde el 2026-11-21 (feed sincronizado, autocompletado con IA al importar); Samsung ES aceptado sin habilitar, Fnac rechazado y el resto pendiente. Para activar otra tienda cuando la aprueben: [`docs/guides/AFFILIATE-ACTIVATION-RUNBOOK.md`](docs/guides/AFFILIATE-ACTIVATION-RUNBOOK.md).

---

## 🧠 Base de Conocimiento Global (OBSIDIAN VAULT)

Este proyecto está formalmente integrado con nuestra base de conocimiento general para todos los proyectos:
📁 **`z:\IA\02_Proyectos\OBSIDIAN VAULT`**

### Reglas Obligatorias para Cualquier Agente de IA:
1. **Consulta Previa Obligatoria al Desarrollar**: Siempre que estemos desarrollando, buscando arquitecturas, configurando endpoints, ajustando Cloudflare o resolviendo errores, **el agente DEBE buscar y consultar información primero en `OBSIDIAN VAULT`** (`OBSIDIAN VAULT/index.md`).
   - Ficha de entidad: `Entities/Proyecto-BuenCholloTech.md`.
   - Conceptos arquitectónicos clave: `Concepts/Despliegue-Edge-Cloudflare-Workers-TanStack.md`, `Concepts/Exposicion-Segura-Cloudflare-Tunnel.md`, `Concepts/Integracion-Supabase-PgBouncer-FastAPI.md`, `Concepts/Flujo-Ramas-CI-CD-Produccion-Develop.md`, `Concepts/Patron-Monolito-Modular-FastAPI.md` y la pasarela `Entities/Servicio-OmniRoute-Gateway.md`.
2. **Referencias cruzadas**: Si el usuario indica *"Hazlo como en el proyecto X"*, consulta las fichas correspondientes en `OBSIDIAN VAULT/Entities/` y `OBSIDIAN VAULT/Concepts/` para respetar las decisiones de diseño adoptadas en otros desarrollos.
3. **Reutilización**: Reutiliza patrones existentes antes de inventar soluciones dispares.
4. **Documentar y Relacionar Obligatoriamente Nuevos Desarrollos e Implementaciones**:
   - Si se añade una nueva funcionalidad relevante, se toma una decisión arquitectónica (ADR), se agrega una integración cloud o se refactoriza un componente:
   - **DEBE documentarse e interrelacionarse de inmediato en `OBSIDIAN VAULT`**.
   - Seguir estrictamente la metodología Wiki-Base (`OBSIDIAN VAULT/SCHEMA.md`):
     - Conservar fuentes inmutables en `RAW/` si aplica.
     - Crear/actualizar fichas en `Entities/` o `Concepts/` con frontmatter YAML (`tags`, `updated: YYYY-MM-DD`, `fuentes`).
     - Sección `## Cross-references` con Wikilinks nativos `[[...]]`, enlazando a las notas conceptuales y SIEMPRE a `[[index]]`, `[[SCHEMA]]` y `[[log]]`.
     - Sección `## Fuentes`.
     - Regla del Vault Cerrado (enlaces de navegación markdown estrictamente internos al Vault; rutas del proyecto como texto plano en backticks).
     - Actualizar obligatoriamente `OBSIDIAN VAULT/index.md` y registrar la entrada en `OBSIDIAN VAULT/log.md`.
5. **Criterio de Síntesis**: No documentes cambios de código menores ni datos efímeros; enfócate en patrones transferibles y lecciones aprendidas.
