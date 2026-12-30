<p align="center">
  <img src="buenchollo-api/app/assets/images/logo-bctech.png" alt="BuenCholloTech Logo" height="140">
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
    <img alt="Estado de la CI" src="https://github.com/Zambudio/buenchollo-app/actions/workflows/ci.yml/badge.svg" height="28">
  </a>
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

Construida con un nivel de rigor de ingeniería de software senior, combina la curación experta con **enriquecimiento inteligente mediante Inteligencia Artificial (OmniRoute / OpenAI)**, **alertas en tiempo real**, **revisión automática de precios con la API oficial de Amazon**, **difusión en Telegram, Instagram, Facebook y WhatsApp** y un **módulo editorial de Blog con editor Tiptap**.

> ⚡ **Web**: [buenchollotech.com](https://buenchollotech.com)  
> 🔗 **Documentación interactiva de la API**: `http://localhost:8000/docs`, solo en local (en producción está desactivada)

---

## 🚀 Características y Desarrollos Destacados

<table>
<tr>
<td width="50%">

### 🤖 Motor de IA Unificado (OmniRoute)
Extracción de atributos, generación de copies persuasivos para Telegram y categorización automática. Prueba varios modelos gratuitos en cascada y, si fallan, la API oficial de OpenAI.

</td>
<td width="50%">

### 🛒 Autocompletado Amazon & Keepa
Pega una URL de Amazon —incluidos los nuevos enlaces **`link.amazon`**— y el sistema extrae automáticamente el **ASIN, título, precio, descuento, imágenes** y enlaza la **gráfica de precios de Keepa**. Las tiendas de **Awin / Tradedoubler** (hoy Coolmod) se importan desde su catálogo oficial con enlace afiliado y textos generados por IA.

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
Integración nativa con **Telegram Bot API**. Permite previsualizar, publicar o programar el mensaje; el enlace general pasa por **`/telegram`** para medir su tráfico sin alterar el enlace afiliado de compra. Cada chollo sale con una **tarjeta de oferta** generada con Pillow (foto, descuento, logo de la tienda, precio y ahorro) y los domingos se publica el resumen **«Los chollos de la semana»** en el canal principal, con un collage de los 10 mejores (1200 × 800, el mismo formato que la tarjeta) y cada enlace detrás de «Ver en Amazon». El texto del post no repite precio ni ahorro: van en la tarjeta. Los chollos de los canales de `INSTAGRAM_CHANNELS` se publican también en el **feed de Instagram** (misma tarjeta, texto con «enlace en la bio»; [ADR-022](docs/adr/ADR-022-publicacion-instagram.md), guía [`INSTAGRAM.md`](docs/guides/INSTAGRAM.md)), activo en @buenchollotech.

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
    API -- "Claves públicas (JWKS) para validar el JWT" --> Auth
    API -- "Productos y precios" --> Amazon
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

Cada decisión técnica relevante tiene su ADR, con el contexto y la justificación.
La lista completa, con el estado de cada uno, está en
[`docs/adr/00-index.md`](docs/adr/00-index.md). Para empezar:
[ADR-001](docs/adr/ADR-001-monolito-modular-fastapi.md) (monolito modular) y
[ADR-002](docs/adr/ADR-002-migracion-baas-a-api-gateway.md) (el frontend solo habla con la API).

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

Pytest (unitarios y de integración con Postgres), Vitest y Playwright. La
referencia de qué se ejecuta y si pasa es la CI:
[`ci.yml`](.github/workflows/ci.yml). Detalle en
[`06-testing-and-quality.md`](docs/project/06-testing-and-quality.md).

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
| [`docs/adr/00-index.md`](docs/adr/00-index.md) | Architecture Decision Records: índice y estado de cada uno |
| [`docs/guides/README.md`](docs/guides/README.md) | Runbooks: entorno local, NAS-SSH, Cloudflare, migraciones, smoke test, redes sociales, publicación automática y afiliación |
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
