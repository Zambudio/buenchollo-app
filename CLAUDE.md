# CLAUDE.md — BuenCholloTech

Instrucciones permanentes para Claude Code en este proyecto.
Este archivo se carga automáticamente en cada conversación.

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
- **Auth**: Supabase Auth (Google OAuth) — el backend valida el JWT en local con las claves públicas de Supabase (JWKS, ADR-010)
- **Storage**: Supabase Storage — subida directa desde el frontend (excepción deliberada al patrón API Gateway)
- **Despliegue**: NAS Synology — Docker container con volumen montado en `buenchollo-api/`
- **CORS**: configurado via `CORS_ORIGINS` en `.env` — lista cerrada al dominio en producción

### Decisiones de arquitectura vigentes

- **ADR-001**: Monolito Modular con FastAPI y Clean Architecture pragmática
- **ADR-002**: Migración de BaaS directo a API Gateway — el frontend nunca llama a Supabase DB directamente
- **ADR-013**: Motor de IA unificado con OmniRoute / OpenCode, fallback de modelos gratuitos
- **ADR-017 a ADR-019**: catálogo permanente, tops comunitarios (retirados por ADR-026) y redes de afiliación. **ADR-026**: categorías en «pasillos». **ADR-027**: publicador automático del blog desde Drive. **ADR-028**: presupuesto de transferencia de Supabase (reglas para jobs e imágenes nuevas). **ADR-029**: publicación automática de chollos. **ADR-034**: lo programado sale con el precio real y avisa en la web. **ADR-035**: tope diario de avisos de alertas y aviso agrupado. **ADR-036**: lo que no está en oferta se enseña como catálogo y lo terminado por fecha vuelve. Índice completo en [`docs/adr/00-index.md`](docs/adr/00-index.md)

---

## Arquitectura del backend (`buenchollo-api/`)

```
app/
├── scheduler.py   # montaje de todos los trabajos periódicos (proceso: run_scheduler.py)
├── core/          # config, database, security, logging (compartido)
└── modules/
    ├── ai/            # motor unificado LLM, fallback multi-modelo, copywriting, categorización
    ├── deals/
    │   ├── domain/        # modelos SQLAlchemy (Deal)
    │   ├── application/   # casos de uso, cleaner_service (caducidad por fecha; ya no borra)
    │   ├── infrastructure/# repositorios, adapters externos
    │   └── api/           # router FastAPI, schemas Pydantic
    ├── products/          # preview Amazon (DIP con Protocols e integración ProductAIEnricher)
    ├── catalog/           # catálogo permanente: products + product_listings, reglas de oferta, qué hacer con lo que vuelve (ADR-017, ADR-033), histórico de precios (ADR-020)
    ├── submissions/       # propuestas de chollos de usuarios: check-link, imágenes (Pillow→WebP), moderación admin
    ├── affiliates/        # canonicalización/reescritores de URL + Awin/Tradedoubler: registro de programas, feeds, importación al editor y reglas de publicación (ADR-019)
    ├── telegram/          # publicación al canal, formato emoji premium, hashtags IA; canal principal con el mensajero o el bot (ADR-031)
    ├── instagram/         # publicación en el feed (cola + job del scheduler), token renovado solo (ADR-022)
    ├── whatsapp/          # publicación en el Canal de WhatsApp vía whatsapp-gateway (cola con ritmo + job, ADR-024)
    ├── facebook/          # publicación en la página de Facebook (cola + job del scheduler, token de página, ADR-025)
    ├── alerts/            # alertas de usuario y matching puro (`matches_alert`)
    ├── notifications/     # notificaciones in-app; tope de 3 de alertas al día y una agrupada (ADR-035)
    ├── emails/            # SMTP, plantillas Jinja, bienvenida y resumen nocturno de alertas
    ├── comments/          # comentarios de chollos
    ├── blog/ · blog_comments/  # CMS del blog (ADR-011) y sus comentarios
    ├── blog_autopublish/  # publicador automático del blog desde Drive: Amazon, quitafondos rembg, portada IA (ADR-027)
    ├── deal_autopilot/    # publicación automática de chollos de Amazon: apagado, prueba o en marcha desde /admin/automatico (ADR-029); también los del dueño que vuelven a estar en oferta (ADR-033)
    ├── store_search/      # «Buscar en otras tiendas»: Amazon y catálogo de Awin a petición, con tope y caché (ADR-032)
    ├── analytics/         # analítica first-party (ADR-014) y búsquedas sin resultado (ADR-030)
    ├── scheduled_deals/   # publicaciones programadas (web + Telegram), con el precio de Amazon al salir (ADR-034)
    ├── scheduled_tasks/   # motor de tareas programadas: revisión diaria de precios (ADR-012)
    ├── categories/        # categorías, resumen /categories/overview, portadas persistentes e intros SEO (ADR-026)
    ├── stores/
    └── users/             # /auth/me, Profile model
```

**Flujo de dependencias**: `api → application → domain ← infrastructure`

El dominio no depende de FastAPI, SQLAlchemy, ni ningún framework externo.

---

## Principios obligatorios

### 1. Arquitectura
- Respetar ADR-001 y ADR-002. No proponer microservicios sin justificación fuerte.
- Los routers no contienen lógica de negocio.
- La lógica va en casos de uso (`application/`).
- Las integraciones externas van en `infrastructure/`.

### 2. Código
- SOLID (especialmente SRP y DIP), DRY, KISS, YAGNI.
- Sin sobreingeniería. Sin abstracciones para un único uso.
- No añadir manejo de errores, validaciones ni features que no se han pedido.
- No añadir docstrings, comentarios ni type hints en código que no se ha tocado.

### 3. FastAPI
- Schemas Pydantic separados de modelos ORM.
- Configuración centralizada en `core/config.py` (pydantic-settings).
- `require_admin` en `core/security.py` — consulta directa a `user_roles`, sin `has_role()`.
- `SUPABASE_KEY` debe ser siempre la `service_role key`.
- Conexión BD: `statement_cache_size=0` obligatorio para compatibilidad con PgBouncer.
- Entre módulos, sin dependencias directas: para reaccionar a lo que hace otro módulo, emitir/escuchar un evento de `app/core/events.py` y registrar el suscriptor en `app/core/bootstrap.py` (ADR-023). Ej.: Telegram emite `DealPostPublished`, Instagram lo escucha.

### 4. Base de datos
- SQLAlchemy async con asyncpg.
- UUIDs: `Uuid(as_uuid=False)` en todos los modelos.
- FK entre módulos: importar el modelo destino en el modelo origen para que SQLAlchemy resuelva las relaciones.
- No mezclar modelos ORM con schemas de API.

### 5. Frontend
- Toda llamada HTTP pasa por `src/services/api/client.ts` (apiClient).
- El token Bearer se adjunta automáticamente desde `supabase.auth.getSession()`.
- No hacer llamadas directas a `supabase.from()` salvo Storage (excepción aprobada).
- Todo cambio visual debe diseñarse, implementarse y verificarse con enfoque mobile-first. La interfaz debe ser totalmente responsive, sin desbordamiento horizontal ni contenido inaccesible, y validarse al menos en anchos móviles y de escritorio antes de cerrarlo.

### 6. Seguridad
- Sin secretos hardcodeados. Todo en `.env`.
- No exponer errores internos al usuario final.
- Validar entradas en la frontera del sistema.

### 7. Testing
- Unitarios para lógica pura (mockear Amazon, OpenAI, Telegram).
- Integración para endpoints y repositorios importantes.
- E2E solo para flujos críticos.
- Tests repetibles, aislados, sin depender de servicios externos reales.

---

## Forma de trabajar

- **Cambios grandes**: analizar, proponer plan y esperar confirmación antes de escribir código.
- **Cambios pequeños**: ejecutar directamente.
- **Al terminar**: indicar archivos modificados, cómo probar, y riesgos o pendientes si los hay.
- **Refactoring**: no hacerlo de forma masiva sin explicar impacto. No cambiar contratos de API sin avisar.
- **Documentación**: actualizar README o docs si cambia el uso del sistema. Proponer ADR cuando haya decisión técnica relevante.
- **No romper** funcionalidad existente ni tests existentes.
- **Recordatorio de deuda técnica y rendimiento**: al **cambiar de tarea** (cuando se cierra algo y se pasa a otra cosa), recuérdame brevemente los ítems de deuda técnica o monitoreo pendientes apuntando a [`docs/project/10-technical-debt.md`](docs/project/10-technical-debt.md). Mantén ese registro al día: al cerrar un item, bórralo de ahí y anota el cierre en `PROJECT_STATUS.md`. Las optimizaciones de rendimiento completadas están resumidas en el «Histórico resumido» de `PROJECT_STATUS.md`. No proponer migrar infraestructura a la nube ni asumir gasto mensual sin que el usuario lo pida explícitamente.

### Flujo de ramas (web en producción)

- La web está **en producción** en `buenchollotech.com`. `main` = producción; `develop` = integración/pruebas.
- Ciclo permanente: trabajar en `develop` → push (genera *preview* en Cloudflare) → validar → `merge develop → main` (deploy a producción). **Nunca** commits directos a `main`.
- **Cambios de dependencias / framework**: solo en `develop` y con CI en verde antes de tocar `main` (un bump a `main` sin verificar puede romper el build de producción).
- **Cambios de panel Cloudflare / `.env` del NAS**: se aplican directos a prod; cada uno con su verificación y rollback. El `.env` del NAS está **excluido del sync de SynologyDrive** (independiente del `.env` local).
- Ante un **aspecto crítico** (entorno roto, CI/hooks fallando, datos/seguridad en riesgo): **parar y resolverlo** antes de avanzar; no ofrecer "seguir o arreglar".

### Entorno local de pruebas

Para probar cualquier cambio en `localhost` antes de desplegar existe un entorno
local completo (web + API + Postgres 17 portable + capturador de correo),
**aislado de la base de datos de producción** y sin Docker:
`.\local-env\bct-local.cmd setup` (una vez por PC) y `.\local-env\bct-local.cmd start`
→ <http://localhost:8080> (correos en <http://localhost:8025>). Pruebas en vivo:
`bct-local.cmd qa` y `bct-local.cmd stress`. Guía completa (qué es local y qué
sigue siendo real, otro PC, problemas conocidos): [`docs/guides/LOCAL-ENV.md`](docs/guides/LOCAL-ENV.md).
No cambies de rama en el share del NAS para probar: el NAS ejecuta esa copia (TD-31);
usa un clon local.

### Memoria y contexto

Las **normas de trabajo y la memoria del proyecto** viven **dentro del repo** en [`.claude/memory/`](.claude/memory/) (versionadas). El índice [`.claude/memory/MEMORY.md`](.claude/memory/MEMORY.md) lista cada nota: forma de trabajo iterativa, no continuar con lo crítico, deps solo en `develop`, método de revisión/auditoría, estado del proyecto, etc. **Consúltalas al inicio de cada sesión** y mantenlas al día (una nota por fichero, con frontmatter; actualiza también el índice).

La guía operativa **viva** de la infraestructura (Cloudflare, túnel, hardening) está en [`docs/guides/Cloudflare.md`](docs/guides/Cloudflare.md); úsala y mantenla al día al tocar infraestructura.

Para conectar por SSH al NAS y reiniciar o reconstruir `buenchollo-api` (Docker, sin `git` en el NAS), sigue [`docs/guides/NAS-SSH.md`](docs/guides/NAS-SSH.md) y el procedimiento de despliegue de [`docs/project/08-deployment.md`](docs/project/08-deployment.md). Los valores reales de acceso no están en el repo: viven en la base de conocimiento privada (OBSIDIAN VAULT).

Cuando una tienda de **Awin o Tradedoubler** apruebe la solicitud de afiliación, sigue [`docs/guides/AFFILIATE-ACTIVATION-RUNBOOK.md`](docs/guides/AFFILIATE-ACTIVATION-RUNBOOK.md): estado actual, script de comprobación de solo lectura y pasos de activación, validación, publicación y cierre.

⚠️ **Al añadir cualquier tienda nueva, ten en cuenta sus publicaciones de Telegram**: cada chollo sale con la tarjeta de oferta, que lleva el logo de la tienda (`buenchollo-api/app/assets/images/stores/<clave>.png`), su color y su icono del enlace. Lista completa en [`docs/guides/TELEGRAM-TARJETA-OFERTA.md`](docs/guides/TELEGRAM-TARJETA-OFERTA.md) («Al añadir una tienda nueva»).

---

## Workflows disponibles (`.agents/workflows/`)

Úsalos como guía cuando aplique:

| Workflow | Cuándo usarlo |
|---|---|
| `crear-feature-siguiendo-clean-architecture.md` | Al implementar cualquier feature nueva |
| `refactorizar-sin-romper-funcionalidad.md` | Al mejorar código existente |
| `disenar-mejorar-tests.md` | Al escribir o revisar tests |
| `documentar-decision-tecnica.md` | Al crear un ADR o documento de arquitectura técnica |
| `auditar-arquitectura.md` | Al revisar el estado general del proyecto |
| `revision-seguridad-basica.md` | Al revisar seguridad de un módulo o feature |

---

## Estado actual

Fotografía completa en [`docs/project/11-current-state.md`](docs/project/11-current-state.md); historial en [`PROJECT_STATUS.md`](PROJECT_STATUS.md). Aquí, solo lo que hay que saber antes de tocar algo:

- **En producción**: web en `https://buenchollotech.com` (Cloudflare Worker, se despliega sola con cada push a `main`) y API en `https://api.buenchollotech.com` (Docker en el NAS por Cloudflare Tunnel; se despliega aparte, [`08-deployment.md`](docs/project/08-deployment.md)).
- **El NAS ejecuta la copia de trabajo del share** (TD-31): mantenla en `main`.
- **La publicación automática de chollos está en marcha** (ADR-029, `/admin/automatico`) y publica cada 15-60 min: antes de reiniciar el scheduler, mira que no haya una a punto de salir. Guía: [`PUBLICACION-AUTOMATICA.md`](docs/guides/PUBLICACION-AUTOMATICA.md).
- **El canal principal de Telegram** sale con la cuenta del dueño por `buenchollo-mensajero`, y con el bot si no puede (ADR-031). Los chollos manuales también van directos ahí y necesitan un 10 % de descuento; los avisos de fallo, siempre a Admin. Guía: [`MENSAJERO-SERVICIO.md`](docs/guides/MENSAJERO-SERVICIO.md).
- **Redes automáticas**: [`INSTAGRAM.md`](docs/guides/INSTAGRAM.md), [`WHATSAPP.md`](docs/guides/WHATSAPP.md) y [`FACEBOOK.md`](docs/guides/FACEBOOK.md). **Blog** desde Drive a las 21:00: [`BLOG-AUTOPUBLICADOR.md`](docs/guides/BLOG-AUTOPUBLICADOR.md).
- **Supabase es el plan gratuito, con 5 GB de transferencia al mes**: cumple las reglas de la [ADR-028](docs/adr/ADR-028-presupuesto-transferencia-supabase.md) en jobs e imágenes nuevas (TD-74, límite el 2027-01-12).
- **Migraciones**: la cabeza se consulta con `alembic heads`; la API las aplica al arrancar ([`MIGRATIONS.md`](docs/guides/MIGRATIONS.md)).
- **Deuda técnica**: [`docs/project/10-technical-debt.md`](docs/project/10-technical-debt.md). Lo más urgente: rotar el token del Cloudflare Tunnel (TD-21).

---

## 🧠 Base de Conocimiento Global (OBSIDIAN VAULT)

Este proyecto está formalmente integrado con nuestra base de conocimiento general para todos los proyectos:
📁 **`z:\IA\02_Proyectos\OBSIDIAN VAULT`**

### Reglas Obligatorias para Claude Code / Agentes de IA:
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

