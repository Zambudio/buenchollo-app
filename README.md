<p align="center">
  <img src="buenchollo-web/src/assets/logo-bctech.png" alt="BuenCholloTech Logo" height="140">
</p>

<h1 align="center">BuenCholloTech</h1>

<p align="center">
  <strong>Plataforma Web Fullstack de Ofertas Tecnológicas, IA y Comunidad en Producción</strong><br>
  <em>Arquitectura profesional de alto rendimiento · Despliegue Edge en Cloudflare + Serverless NAS</em>
</p>

<p align="center">
  <a href="https://buenchollotech.com">
    <img alt="Production Web" src="https://img.shields.io/badge/Production-buenchollotech.com-0055FF?style=for-the-badge&logo=cloudflare&logoColor=white">
  </a>
  <a href="https://github.com/Zambudio/buenchollo-app/actions/workflows/ci.yml">
    <img alt="CI Status" src="https://img.shields.io/badge/CI%2FCD-Passing-22c55e?style=for-the-badge&logo=githubactions&logoColor=white">
  </a>
  <img alt="Tests" src="https://img.shields.io/badge/Tests-1440%20Passing-22c55e?style=for-the-badge&logo=vitest&logoColor=white">
  <img alt="Security" src="https://img.shields.io/badge/Security-OWASP%20Audited-059669?style=for-the-badge&logo=shieldsdotio&logoColor=white">
</p>

<p align="center">
  <img alt="Python 3.11" src="https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-0.136-009688?logo=fastapi&logoColor=white">
  <img alt="React 19" src="https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black">
  <img alt="TypeScript Strict" src="https://img.shields.io/badge/TypeScript-Strict-3178C6?logo=typescript&logoColor=white">
  <img alt="Cloudflare Workers" src="https://img.shields.io/badge/Cloudflare-Workers-F38020?logo=cloudflare&logoColor=white">
  <img alt="PostgreSQL / Supabase" src="https://img.shields.io/badge/PostgreSQL-Supabase-336791?logo=postgresql&logoColor=white">
  <img alt="Docker" src="https://img.shields.io/badge/Docker-NAS%20Synology-2496ED?logo=docker&logoColor=white">
</p>

---

## 🌟 Visión General

**BuenCholloTech** es una plataforma web en producción de alta tecnología diseñada para la agregación, curación y automatización comunitaria de **ofertas y productos tecnológicos**.

Construida con un nivel de rigor de ingeniería de software senior, combina la curación experta con **enriquecimiento inteligente mediante Inteligencia Artificial (OmniRoute / OpenAI)**, **alertas en tiempo real**, **scraping automatizado de precios (Amazon / Keepa)**, **difusión multicanal a Telegram** y un **módulo editorial de Blog con editor Tiptap**.

> ⚡ **Live Demo**: [buenchollotech.com](https://buenchollotech.com)  
> 🔗 **API Gateway Docs**: [api.buenchollotech.com/docs](https://api.buenchollotech.com/docs)

---

## 🚀 Características y Desarrollos Destacados

<table>
<tr>
<td width="50%">

### 🤖 Motor de IA Unificado (OmniRoute)
Extracción de atributos, generación de copies persuasivos para Telegram y categorización automática. Integrado con fallback a modelos gratuitos y arquitectura extensible para asistentes conversacionales.

</td>
<td width="50%">

### 🛒 Autocompletado Amazon & Keepa
Pega una URL de Amazon —incluidos los nuevos enlaces **`link.amazon`**— y el sistema extrae automáticamente el **ASIN, título, precio, descuento, imágenes** e integra la **gráfica de historial de precios de Keepa** en tiempo real. Las tiendas de **Awin / Tradedoubler** (hoy Coolmod) se importan desde su catálogo oficial con enlace afiliado y textos generados por IA.

</td>
</tr>
<tr>
<td width="50%">

### ⏰ Motor de Tareas Programadas (Cron)
Servicio en background asíncrono para la **revisión automática de precios**, caducidad programada de ofertas y ejecución de tareas de mantenimiento recurrentes.

</td>
<td width="50%">

### ✍️ Módulo de Blog con Editor Tiptap
Plataforma de publicaciones técnicas y guías de compra con editor **WYSIWYG rich-text**, categorías dedicadas, hilos de comentarios y votaciones comunitarias.

</td>
</tr>
<tr>
<td width="50%">

### 🔔 Alertas & Notificaciones In-App
Motor de *matching* de alta velocidad en backend. Notifica a usuarios según criterios personalizados (precio máximo, % de descuento, palabras clave, marcas o tiendas).

</td>
<td width="50%">

### ✈️ Distribución Multicanal a Telegram
Integración nativa con **Telegram Bot API**. Permite previsualizar, publicar o programar el mensaje; el enlace general pasa por **`/telegram`** para medir su tráfico sin alterar el enlace afiliado de compra. Cada chollo sale con una **tarjeta de oferta** generada con Pillow (foto, descuento, logo de la tienda, precio y ahorro) y los domingos se publica el resumen **«Los chollos de la semana»** con un collage de los 10 mejores (1200 × 800, el mismo formato que la tarjeta). El texto del post no repite precio ni ahorro: van en la tarjeta. Los chollos de los canales de `INSTAGRAM_CHANNELS` se publican también en el **feed de Instagram** (misma tarjeta, texto con «enlace en la bio»; [ADR-022](docs/adr/ADR-022-publicacion-instagram.md), guía [`INSTAGRAM.md`](docs/guides/INSTAGRAM.md)), activo en @buenchollotech.

</td>
</tr>
<tr>
<td width="50%">

### 🌐 Arquitectura Edge + Cloudflare Tunnel
Frontend desplegado serverless en **Cloudflare Workers** (SSR). Backend FastAPI en **NAS Synology** expuesto mediante **Cloudflare Tunnel (Zero-Trust)** sin abrir puertos en el router.

</td>
<td width="50%">

### 📊 Dashboard Admin & Audit Log
Panel de control con métricas agregadas (chollos, tráfico, usuarios, favoritas) y registro de auditoría inmutable (**`admin_audit_log`**) trazable por `request_id` único.

</td>
</tr>
<tr>
<td width="50%">

### 👁️ Analítica First-Party
Visitas, visitantes únicos, sesiones, procedencia, lecturas del blog y conversión Telegram → blog, con contador público por artículo y exclusión del dispositivo del administrador.

</td>
<td width="50%">

### 🗓️ Edición de Publicaciones Programadas
Calendario administrativo con edición integral de los datos web —incluidas categoría y subcategoría— y control independiente del contenido de Telegram.

</td>
</tr>
</table>

---

## 🏛️ Arquitectura del Sistema

El sistema implementa un **Monolito Modular con Clean Architecture pragmática** ([ADR-001](docs/adr/ADR-001-monolito-modular-fastapi.md)) y un **API Gateway FastAPI** ([ADR-002](docs/adr/ADR-002-migracion-baas-a-api-gateway.md)). El cliente frontend se comunica de forma estricta a través de endpoints REST versionados (`/v1`).

```mermaid
flowchart LR
    Browser["🌐 Browser / Cliente<br/>(React 19 + TS)"]

    subgraph cloudflare ["⚡ Cloudflare Edge"]
        Workers["⚡ Cloudflare Workers<br/>(SSR Frontend)"]
        Tunnel["🔐 Cloudflare Tunnel<br/>(Zero-Trust API)"]
    end

    subgraph nas ["🏠 NAS Synology — Docker"]
        API["🐍 FastAPI Gateway<br/>buenchollo-api (/v1)"]
    end

    subgraph supa ["☁️ Supabase Cloud"]
        Auth["🔑 Auth (Google OAuth)"]
        DB[("🐘 PostgreSQL<br/>(RLS + PgBouncer)")]
        Storage["📦 Storage (Media)"]
    end

    subgraph ext ["🔌 Servicios & APIs Externas"]
        Amazon["🛒 Amazon Creators & Keepa"]
        AI["🤖 OmniRoute AI Engine"]
        Telegram["✈️ Telegram Bot API"]
        Sentry["📊 Sentry Telemetry"]
    end

    Browser --> Workers
    Browser -- "HTTPS /v1" --> Tunnel --> API
    Workers -. "Auth & Assets" .-> Auth & Storage

    API -- "SQLAlchemy Async" --> DB
    API -- "Valida JWT" --> Auth
    API -- "Scraping & Precios" --> Amazon
    API -- "Generación & Copy" --> AI
    API -- "Publicación" --> Telegram
    API -- "Observabilidad" --> Sentry

    classDef client fill:#0f172a,stroke:#0ea5e9,color:#e2e8f0
    classDef internal fill:#1e1b4b,stroke:#818cf8,color:#e2e8f0
    classDef ext fill:#14532d,stroke:#22c55e,color:#e2e8f0
    class Auth,DB,Storage,Amazon,AI,Telegram,Sentry ext
    class API,Workers,Tunnel internal
    class Browser client
```

---

## 🛠️ Principios de Ingeniería & Clean Architecture

El backend Python sigue la regla de **Inversión de Dependencias (DIP)** utilizando los `Protocols` nativos para mantener un acoplamiento nulo entre la infraestructura y las reglas de negocio.

```
buenchollo-api/app/modules/<dominio>/
├── domain/            # Reglas de negocio puras, modelos SQLAlchemy e interfaces (Protocols)
├── application/       # Casos de uso e orquestación de servicios (sin acoplamiento a HTTP)
├── infrastructure/    # Adaptadores externos (Amazon, OpenAI, Telegram, Repositorios SQL)
└── api/               # Router FastAPI, esquemas Pydantic y serialización HTTP
```

### 📜 6 Reglas de Diseño Inviolables

1. **HTTP Aislado**: El Router únicamente recibe peticiones HTTP, valida esquemas Pydantic y delega al Caso de Uso.
2. **Casos de Uso Independientes**: Ubicados en `application/`, sin conocimiento de FastAPI ni frameworks de transporte.
3. **Persistencia Encapsulada**: La capa de infraestructura (`repositories/`) es la única con permiso para interactuar con la Base de Datos.
4. **Desacoplamiento entre Dominios**: Los módulos no se importan cruzadamente de forma directa; lo compartido reside en `core/`.
5. **Inversión de Dependencias**: Cualquier integración de terceros (Amazon, Telegram, IA) implementa una interfaz definida en el dominio.
6. **Frontera de Seguridad Restringida**: La base de datos no es accesible directamente desde el cliente.

---

## 📋 ADRs (Architecture Decision Records)

El proyecto cuenta con **22 ADRs formalizados** que documentan el contexto y la justificación de cada hito técnico:

| # | Título | Decisión | Estado |
|---|---|---|---|
| [ADR-001](docs/adr/ADR-001-monolito-modular-fastapi.md) | Monolito Modular con FastAPI | Clean Architecture pragmática por dominios | 🔄 Superado parcialmente (ADR-002) |
| [ADR-002](docs/adr/ADR-002-migracion-baas-a-api-gateway.md) | Eliminación de llamadas BaaS directas | Frontend habla únicamente con FastAPI Gateway | ✅ Cumplido |
| [ADR-003](docs/adr/ADR-003-autenticacion-supabase-jwt.md) | Autenticación basada en Supabase Auth | Validación de tokens JWT en backend server-side | ✅ Aceptado |
| [ADR-004](docs/adr/ADR-004-persistencia-sqlalchemy-pgbouncer.md) | Persistencia Asíncrona | SQLAlchemy 2 async + asyncpg + PgBouncer pooler | ✅ Aceptado |
| [ADR-005](docs/adr/ADR-005-validacion-doble-frontera.md) | Validación en Doble Frontera | Zod en cliente (UX) + Pydantic v2 en servidor (Seguridad) | ✅ Aceptado |
| [ADR-006](docs/adr/ADR-006-rls-service-role.md) | Hardening de Base de Datos | RLS obligatorio en tablas públicas + service_role key | ✅ Aceptado |
| [ADR-007](docs/adr/ADR-007-di-fastapi-depends.md) | Inyección de Dependencias | Inyección nativa con `Depends` de FastAPI | ✅ Aceptado |
| [ADR-008](docs/adr/ADR-008-estrategia-calidad-testing.md) | Estrategia de Calidad y Testing | Pirámide de testing 100/80/0 + Quality Gates | ✅ Aceptado |
| [ADR-009](docs/adr/ADR-009-uso-de-ia-en-desarrollo.md) | Desarrollo Asistido por IA | Uso supervisado de Claude Code con reglas en `CLAUDE.md` | ✅ Aceptado |
| [ADR-010](docs/adr/ADR-010-validacion-jwt-local.md) | Optimización de Verificación JWT | Decodificación local mediante claves públicas de Supabase | ✅ Aceptado |
| [ADR-011](docs/adr/ADR-011-blog-tiptap-editor.md) | Motor de Contenido y Blog | Integración de editor WYSIWYG Tiptap + comentarios | ✅ Aceptado |
| [ADR-012](docs/adr/ADR-012-motor-tareas-programadas.md) | Motor Asíncrono de Crons | Scheduled tasks engine en background sin dependencias pesadas | ✅ Aceptado |
| [ADR-013](docs/adr/ADR-013-motor-ia-unificado-omniroute-modelos-gratuitos.md) | OmniRoute AI Engine | Router unificado de modelos LLM con fallback resiliente | ✅ Aceptado |
| [ADR-014](docs/adr/ADR-014-analitica-first-party-atribucion-sesiones.md) | Analítica first-party | Atribución por sesión, privacidad y contador público del blog | ✅ Aceptado |
| [ADR-015](docs/adr/ADR-015-ingesta-imagenes-backend.md) | Ingesta de imágenes de usuarios | Pillow → WebP → Storage, fetcher anti-SSRF | ✅ Aceptado |
| [ADR-016](docs/adr/ADR-016-propuestas-comunidad-y-afiliados.md) | Propuestas de comunidad | Tabla separada, reescritores de afiliado, acortadores bloqueados | ✅ Aceptado |
| [ADR-017](docs/adr/ADR-017-catalogo-permanente.md) | Catálogo permanente | Los chollos ya no se borran; productos, listings y ofertas | ✅ Aceptado |
| [ADR-018](docs/adr/ADR-018-tops-comunitarios-productos.md) | Tops comunitarios | Votos de producto y clasificación por categoría | ⛔ Sustituido por ADR-026 |
| [ADR-019](docs/adr/ADR-019-redes-afiliacion-awin-tradedoubler.md) | Redes de afiliación | Awin y Tradedoubler en el editor de chollos | ✅ Aceptado |
| [ADR-020](docs/adr/ADR-020-historico-de-precios.md) | Histórico de precios | Histórico propio para todas las tiendas | ✅ Aceptado |
| [ADR-021](docs/adr/ADR-021-tarjeta-oferta-telegram.md) | Tarjeta de oferta en Telegram | Imagen de cada chollo generada con Pillow | ✅ Aceptado |
| [ADR-022](docs/adr/ADR-022-publicacion-instagram.md) | Publicación en Instagram | Los chollos del canal salen también en el feed (API oficial) | ✅ Aceptado |
| [ADR-026](docs/adr/ADR-026-categorias-pasillos.md) | Categorías en «pasillos» | Resumen agregado, portada persistente e intro SEO; retirada de los tops | ✅ Aceptado |
| [ADR-027](docs/adr/ADR-027-publicador-automatico-blog.md) | Publicador automático del blog | Artículos desde Drive, quitafondos rembg y portada fotográfica | 📝 Propuesta |

---

## ⚡ Stack Tecnológico

| Capa | Tecnologías | Propósito |
|---|---|---|
| **Frontend** | React 19 · TypeScript Strict · Vite · TanStack Router · TanStack Query · Tailwind CSS · shadcn/ui · Tiptap Editor | UI/UX interactiva de alto rendimiento con SSR en Edge |
| **Backend** | Python 3.11 · FastAPI 0.136 · SQLAlchemy 2.0 Async · asyncpg · Pydantic v2 · SlowAPI | API Gateway asíncrono de alta velocidad |
| **Persistencia & Auth** | PostgreSQL (Supabase Managed) · Supabase Auth (Google OAuth) · Supabase Storage | Base de datos relacional con RLS, autenticación y storage |
| **Edge & Cloud** | Cloudflare Workers · Cloudflare Tunnel · Cloudflare WAF | Despliegue global en Edge con túnel Zero-Trust hacia el NAS |
| **Integraciones** | Amazon Creators API · Keepa API · OpenAI (GPT-6 Luna) / OmniRoute · Telegram Bot API · Instagram Graph API · Sentry SaaS | Extracción de datos, IA, notificaciones push y telemetría |
| **DevOps & QA** | GitHub Actions · Docker & Compose · Husky · Vitest · Playwright · Alembic | Pipeline CI/CD automatizado, tests y migraciones |

---

## 🧪 Estrategia de Testing & Calidad

> 📊 **1 903 tests automatizados**, recontados el 2026-12-03: 1 282 Pytest
> (1 216 unitarios + 66 de integración), 584 Vitest y 37 E2E Playwright.

```bash
# 🐍 Ejecución de Suite Backend (Unitarios + Seguridad)
cd buenchollo-api
pytest -q -m "not integration"

# 🧪 Ejecución de Suite Frontend (Unitarios + Componentes)
cd buenchollo-web
npm run test:run

# 🎭 Pruebas End-to-End (E2E)
cd buenchollo-web
npm run test:e2e

# 🛡️ Pipeline Completo de Calidad (Typecheck + Lint + Tests)
npm run quality:full
```

---

## 🛡️ Seguridad & DevSecOps

- **Security by Design**: Superficie de ataque reducida mediante API Gateway.
- **Defensa en Profundidad**: RLS activado en todas las tablas públicas de negocio; una prueba de regresión impide crear tablas nuevas sin habilitarlo.
- **Protección HTTP**: Headers de seguridad aplicados globalmente (`CSP`, `HSTS`, `X-Frame-Options`, `X-Content-Type-Options`, `Referrer-Policy`).
- **Mitigación DoS & SSRF**: Rate limiting adaptativo con SlowAPI y allowlist estricta de dominios para la extracción de ofertas.
- **Auditoría DevSecOps**: CI integrado con `pip-audit`, `npm audit` y escaneo de secretos.

---

## 💻 Desarrollo Local

```bash
# 1. Clonar el repositorio
git clone https://github.com/Zambudio/buenchollo-app.git
cd buenchollo-app

# 2. Configurar Hooks de Husky
npm install

# 3. Inicializar Backend (Python 3.11)
cd buenchollo-api
python -m venv .venv
.venv\Scripts\Activate.ps1   # Windows (o source .venv/bin/activate en Linux/macOS)
pip install -r requirements-dev.txt
cp .env.example .env         # Configurar credenciales
uvicorn app.main:app --reload --port 8000

# 4. Inicializar Frontend (en otra terminal)
cd buenchollo-web
npm install
cp .env.example .env.local   # Configurar endpoints
npm run dev
```

---

## 🗺️ Documentación

| Documento | Contenido |
|---|---|
| [`docs/project/00-index.md`](docs/project/00-index.md) | Operativa numerada: instalación, estructura, configuración, flujo, testing, seguridad, despliegue, troubleshooting |
| [`docs/project/11-current-state.md`](docs/project/11-current-state.md) | Estado actual verificado |
| [`docs/project/10-technical-debt.md`](docs/project/10-technical-debt.md) | Deuda técnica abierta |
| [`docs/adr/00-index.md`](docs/adr/00-index.md) | Architecture Decision Records (ADR-001 a ADR-019) |
| [`docs/guides/README.md`](docs/guides/README.md) | Runbooks: entorno local, NAS-SSH, Cloudflare, migraciones, smoke test, redes de afiliación |
| [`PROJECT_STATUS.md`](PROJECT_STATUS.md) | Bitácora de cambios |
| [`CONTEXT.md`](CONTEXT.md) · [`PRODUCT.md`](PRODUCT.md) | Glosario de dominio y contexto de producto |
| [`SECURITY.md`](SECURITY.md) | Política de seguridad |
| [`CLAUDE.md`](CLAUDE.md) · [`AGENTS.md`](AGENTS.md) | Instrucciones para agentes de IA |

---

## 👤 Autor

**Pedro Zambudio** — *Fullstack Software Engineer & AI Systems Architect*

- 🌐 **Web en Producción**: [buenchollotech.com](https://buenchollotech.com)
- 🐙 **GitHub**: [@Zambudio](https://github.com/Zambudio)
- 📧 **Contacto / Email**: `contacto@buenchollotech.com`
