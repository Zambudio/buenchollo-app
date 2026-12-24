# 🗂️ 03 · Estructura del proyecto

> **TL;DR** · Monorepo con backend FastAPI + frontend React + carpeta
> `docs/` organizada en operativa y arquitectura. Backend con Clean Architecture
> pragmática por módulo. Frontend organizado por features. Reglas
> claras de **dónde añadir cada cosa**.

---

## 🌳 Monorepo

```
buenchollo-app/
│
├── 🐍 buenchollo-api/         Backend FastAPI · Python
├── ⚛️ buenchollo-web/         Frontend React · TypeScript · Vite
│
├── 💬 whatsapp-gateway/       Pasarela del Canal de WhatsApp (Node, contenedor propio)
├── ✉️ telegram-mensajero/     Mensajero de Telegram con la cuenta del dueño: autorización, prueba y servicio del NAS (Telethon)
├── 🖥️ local-env/              Entorno local de pruebas (`bct-local.cmd`)
├── 📚 docs/                   Documentación
│   ├── project/               ← Operativa del repo (este árbol)
│   ├── adr/                   ← Decisiones arquitectónicas (índice en 00-index.md)
│   └── guides/                ← Runbooks operativos (NAS, Cloudflare, local, redes, afiliación)
│
├── ⚙️ .github/
│   ├── workflows/             ← ci.yml, telegram-mensajero.yml y uptime.yml
│   └── dependabot.yml         ← Updates semanales agrupados
│
├── 🪝 .husky/                 Quality gates locales (pre-commit, pre-push)
│
├── 📄 package.json            Root: sólo Husky devDependency
├── 📄 README.md
├── 📄 CLAUDE.md · AGENTS.md   Instrucciones para asistentes IA
├── 📄 CONTEXT.md · PRODUCT.md Glosario de dominio y contexto de producto
├── 📄 PROJECT_STATUS.md       Bitácora de cambios (CHANGELOG en prosa)
└── 📄 SECURITY.md             Política de divulgación responsable
```

---

## 🐍 Backend — `buenchollo-api/`

> **Estilo**: Clean Architecture **pragmática**, no purista.
> Una carpeta por módulo de dominio con **4 capas dentro**.

```
buenchollo-api/app/
├── main.py                        API
├── scheduler.py · run_scheduler.py Jobs y contenedor del scheduler
├── 🎨 assets/                     Imágenes y fuentes de la tarjeta de oferta
├── 🧠 core/                       Infraestructura compartida
│   ├── config.py                  Settings (pydantic-settings)
│   ├── database.py                Engine SQLAlchemy async + get_db
│   ├── security.py                get_current_user, require_admin
│   ├── exceptions.py              Jerarquía DomainError
│   ├── request_id.py              ContextVar + middleware
│   ├── rate_limit.py              SlowAPI por CF-Connecting-IP + límite por usuario
│   ├── ssrf.py                    Comprobación de IP destino (SSRF)
│   ├── body_limit.py              Límite de cuerpo ASGI: 1 MB y excepciones por ruta
│   ├── redaction.py               Quita secretos del registro y de Sentry
│   ├── security_headers.py        CSP, X-Frame, HSTS en prod
│   ├── sentry.py                  LoggingIntegration + before_send
│   ├── audit/                     Audit log para acciones admin
│   ├── events.py                  Bus de eventos en proceso (ADR-023)
│   ├── bootstrap.py               Registra los suscriptores del bus (API y scheduler)
│   ├── jobs.py                    Sesión de BD de los jobs de fondo
│   ├── health.py                  /health y /health/ready
│   ├── network_posts.py · channels.py  Piezas comunes de las colas de redes
│   ├── discount.py · text.py · cache_headers.py · personal_data.py
│   │                              Descuento, texto, caché HTTP y datos personales
│   └── logging.py                 JSON con request_id
│
├── 🧱 modules/                    1 carpeta por dominio
│   └── <dominio>/
│       ├── 📦 domain/             Modelos SQLAlchemy + excepciones
│       ├── 🎯 application/        Servicios / casos de uso
│       ├── 🔌 infrastructure/     Repositorios + clientes externos
│       └── 🌐 api/                Router FastAPI + schemas Pydantic
│
└── 🧪 tests/                      Unitarios + integración (marker)

buenchollo-api/
├── 🛠️ alembic/                    Migraciones versionadas
├── 📜 supabase/migrations/        Histórico SQL pre-Alembic
└── 🧰 scripts/                    Copia de la BD, blog, afiliación, estrés…
```

### 🧱 Módulos de dominio

La lista, con lo que hace cada uno, está en
[`CLAUDE.md`](../../CLAUDE.md#arquitectura-del-backend-buenchollo-api).

### 🔄 Flujo de dependencias

```
       ┌───────┐
       │  api  │
       └───┬───┘
           ▼
     ┌────────────┐
     │application │
     └─────┬──────┘
           ▼
     ┌──────────┐         ┌────────────────┐
     │  domain  │ ◀────── │ infrastructure │
     └──────────┘         └────────────────┘
```

> 🔴 **Regla**: el dominio **no depende** de FastAPI ni SQLAlchemy.

> 🔀 **Entre módulos**: un módulo no importa la aplicación ni la infraestructura de otro para reaccionar a lo que
> hace. Emite un evento (`app/core/events.py`) y quien quiera se suscribe en `app/core/bootstrap.py`. Ejemplo:
> `telegram` emite `DealPostPublished` e `instagram`, `whatsapp` y `facebook` lo escuchan; los avisos al administrador van como `AdminAlert`.
> Detalle: [ADR-023](../adr/ADR-023-bus-de-eventos-entre-modulos.md).

### 📜 Reglas de los routers

> Los routers **sólo hablan HTTP**. Toda la lógica vive en `application/`.

📚 Justificación completa: [ADR-001](../adr/ADR-001-monolito-modular-fastapi.md).

---

## ⚛️ Frontend — `buenchollo-web/`

> **Estilo**: organización **por features** (no por tipos de archivo).

```
src/
├── 📁 routes/                     TanStack Router file-based
│   ├── __root.tsx                 Providers (QueryClient, Auth, Toaster)
│   ├── index.tsx                  🏠 Home (portada y feed)
│   ├── chollo.$slug.tsx           📄 Detalle
│   ├── explorar.tsx               🔍 Búsqueda
│   ├── alertas.tsx                🔔 Lista
│   ├── alertas_.nueva.tsx         🆕 Crear alerta
│   ├── admin.tsx                  🛠️ Layout del panel
│   ├── admin.chollos.tsx          📦 CRUD chollos
│   ├── admin.analitica.tsx        📊 Audiencia y atribución
│   ├── admin.blog.tsx             📝 Gestión editorial
│   ├── admin.tareas-programadas.tsx ⏱️ Mantenimiento recurrente
│   ├── admin.categorias.tsx       🏷️ CRUD categorías
│   ├── admin.tiendas.tsx          🏪 CRUD tiendas
│   ├── admin.propuestas.tsx       🙋 Cola de moderación de propuestas
│   ├── admin.automatico.tsx       🎯 Publicación automática
│   ├── admin.afiliacion.tsx       🔗 Awin y Tradedoubler
│   ├── admin.usuarios.tsx         👤 Usuarios
│   ├── categorias.tsx · categoria.$slug.tsx  🏷️ Pasillos y categoría
│   ├── favoritos.tsx · notificaciones.tsx · notificaciones_.$groupId.tsx · perfil.tsx
│   ├── publicar.tsx               ➕ Proponer un chollo (2 pasos)
│   ├── mis-chollos.tsx            📋 Propuestas del usuario y su estado
│   ├── blog.tsx / blog_.$slug.tsx 📰 Blog público
│   ├── black-friday.tsx           🛍️ Landing de campaña (lib/campaigns.ts)
│   └── telegram.tsx · whatsapp.tsx · instagram.tsx · facebook.tsx
│                                  📈 Entradas atribuidas por canal (utm_source)
│
├── 🎨 features/                   Dominios funcionales
│   ├── deals/components/          DealCard · Comments · ShareBox
│   ├── home/                      HomeHero (hero de portada) · HomeSidebar · SiteFaq
│   ├── campaigns/                 CampaignHero (rótulo de neón de campaña)
│   ├── categories/                Pasillos, cabecera y editor de categorías
│   ├── store-search/              «Buscar en otras tiendas»
│   ├── comments/                  Hilo de comentarios común (chollos y blog)
│   ├── auth/                      Piezas de acceso y perfil
│   ├── admin/                     Componentes y hooks del panel
│   ├── analytics/                 Tracking público + dashboard admin
│   ├── blog/                      Editor Tiptap + render público
│   ├── alerts/components/         RecommendedAlertsBlock
│   ├── notifications/             NotificationsPopover · useUnreadNotifications
│   ├── submissions/               Formulario, comprobación de enlace, subida de imágenes,
│   │                              /mis-chollos, botón "+ Publicar chollo"
│   └── telegram/components/       TelegramPanel
│
├── 🧩 components/
│   ├── layout/                    Chrome compartido
│   │                              SocialLinks: iconos de Facebook, Instagram,
│   │                              Telegram y WhatsApp (barra y pie)
│   └── ui/                        Primitivos shadcn (no modificar)
│
├── 📡 services/api/               Único cliente HTTP
│   ├── client.ts                  fetchWithAuth + ApiError class
│   ├── deals.ts                   + isDuplicateDealError
│   ├── comments.ts · alerts.ts · notifications.ts · …
│
├── 🧠 lib/                        Lógica pura — CORE (90%+ cov)
│   ├── format.ts                  formatPrice · calculateDiscount · …
│   ├── errors.ts                  errorMessage(unknown → string)
│   ├── constants.ts               DEAL_STATUS_OPTIONS · …
│   ├── query-client.ts            Config TanStack Query
│   └── validation/                Zod schemas
│
├── 🪝 hooks/
│   └── useAuth.tsx                AuthProvider
│
├── 🔌 integrations/
│   └── supabase/                  Cliente lazy + tipos generados
│
└── 🧪 test/utils.tsx               renderWithProviders compartido
```

### 📜 Reglas de oro frontend

> 🔴 **1.** Toda llamada HTTP pasa por `services/api/`.
> Nunca `fetch` directo, nunca `supabase.from()`.

> 🔴 **2.** Supabase sólo para Auth y Storage desde el cliente.
> Documentado en [ADR-002](../adr/ADR-002-migracion-baas-a-api-gateway.md).

> 🔴 **3.** Validación con Zod en cliente + Pydantic en servidor.
> Doble frontera ([ADR-005](../adr/ADR-005-validacion-doble-frontera.md)).

> 🔴 **4.** TanStack Query para fetching. Hooks por feature. No
> `useEffect + setState` manual.

---

## 🎨 Sistema de UI / iconografía dinámica

Las **categorías llevan icono dinámico desde la BD** usando
**Lucide React** y un **Icon Mapper**.

### 🔄 Flujo

```
1. Tabla `categories` guarda un string `icon` (p.ej. "laptop")
        │
        ▼
2. components/layout/CategoriesDrawer.tsx mapea string → componente:
        │
        ▼
   const ICONS: Record<string, LucideIcon> = {
     laptop: Laptop,
     energy: Zap,
     cpu: Cpu,
     // ...
   };
        │
        ▼
3. Render:
        │
        ▼
   const Icon = (c.icon ? ICONS[c.icon] : null) ?? Sparkles;  // fallback
```

### 💡 Por qué SVG (Lucide)

- 📐 Escalan sin pérdida
- 🪶 Peso mínimo
- 🎨 Se estilizan con clases Tailwind directamente
- 🚫 Evita CDN externo de imágenes

### ✏️ Para añadir categoría con icono nuevo

```
1. Elegir nombre en lucide.dev
2. Importar el componente en CategoriesDrawer.tsx
3. Añadir entrada en ICONS
4. Actualizar BD con la clave
```

---

## 📋 Dónde añadir nuevas funcionalidades

> 💡 **Regla**: una funcionalidad → como mucho un módulo backend +
> una feature frontend.

| Tipo de cambio | Dónde |
|---|---|
| 🧱 Nueva entidad de dominio | Nuevo módulo en `buenchollo-api/app/modules/<dominio>/` con las 4 capas |
| 🛠️ Nuevo endpoint admin | `<dominio>/api/router.py` con `Depends(require_admin)` + audit_log |
| 🎨 Nuevo componente UI compartido | `components/` si es chrome; `features/<dominio>/components/` si es de un dominio |
| 📁 Nueva ruta pública | `routes/` (file-based) |
| 🪝 Hook que consume API | `features/<dominio>/hooks/` con TanStack Query |
| 🧠 Función pura reutilizable | `lib/` con test al lado |

---

<p align="center">
  <a href="02-installation-and-setup.md">← Anterior: Instalación</a> ·
  <a href="00-index.md">Índice</a> ·
  <a href="04-configuration.md">Siguiente: Configuración →</a>
</p>
