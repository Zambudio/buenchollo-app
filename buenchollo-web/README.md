# ⚛️ buenchollo-web

> **Frontend de BuenCholloTech**. React 19 con SSR (TanStack Start sobre
> Cloudflare Workers), TypeScript strict, Vite, TanStack Router/Query,
> Tailwind y shadcn/ui.

<p align="center">
  <img alt="react" src="https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black">
  <img alt="typescript" src="https://img.shields.io/badge/TypeScript-strict-3178C6?logo=typescript&logoColor=white">
  <img alt="vite" src="https://img.shields.io/badge/Vite-7-646CFF?logo=vite&logoColor=white">
</p>

> 🚪 Se comunica **exclusivamente** con `buenchollo-api` mediante el
> cliente HTTP centralizado en `src/services/api/`. Las consultas a
> la BD nunca pasan por el cliente directamente — van por la API
> ([ADR-002](../docs/adr/ADR-002-migracion-baas-a-api-gateway.md)).
>
> 🔐 Sólo se usa Supabase directamente para **Auth** (OAuth Google)
> y **Storage** (subida de imágenes desde el panel admin).

📚 Documentación operativa completa:
[`../docs/project/`](../docs/project/00-index.md).

---

## 🚀 Setup rápido

```bash
# 📦 Dependencias (npm, no pnpm — el monorepo usa Husky con package.json root)
npm install

# 🔑 Variables de entorno
cp .env.example .env.local
# 👉 Editar .env.local

# 🚀 Arrancar
npm run dev
```

> 🌐 Servidor en `http://localhost:8080` (fijado en `vite.config.ts`; si está
> ocupado, Vite usa el siguiente libre).

📚 Setup completo:
[`../docs/project/02-installation-and-setup.md`](../docs/project/02-installation-and-setup.md).

---

## ⚙️ Variables de entorno

| Variable                           | Obligatoria | Descripción                                   |
| ---------------------------------- | ----------- | --------------------------------------------- |
| 🔑 `VITE_SUPABASE_URL`             | ✅          | URL del proyecto Supabase                     |
| 🔐 `VITE_SUPABASE_PUBLISHABLE_KEY` | ✅          | **anon key** (pública). ⚠️ Nunca service_role |
| 🌐 `VITE_API_URL`                  | ✅          | Base de `buenchollo-api` (sin `/v1`)          |
| 🐛 `VITE_SENTRY_DSN`               | —           | Errores del navegador; vacío = desactivado    |

> ⚠️ Las `VITE_*` se **embeben en el JavaScript del cliente** al
> hacer `npm run build`. Cualquier valor que pongas aquí es público.
> 🚨 Nunca pongas la `service_role key` de Supabase.

---

## 🛠️ Scripts

### 💻 Desarrollo

| Comando         | Para qué                  |
| --------------- | ------------------------- |
| `npm run dev`   | vite dev con hot-reload   |
| `npm run build` | Worker (SSR) y estáticos  |

### 🧪 Calidad

| Comando             | Para qué              |
| ------------------- | --------------------- |
| `npm run lint`      | ESLint estricto       |
| `npm run typecheck` | tsc --noEmit (strict) |
| `npm run format`    | Prettier              |

### 🧪 Tests

| Comando                 | Para qué                      |
| ----------------------- | ----------------------------- |
| `npm run test`          | Vitest watch                  |
| `npm run test:run`      | Vitest, una pasada            |
| `npm run test:coverage` | Con threshold en `src/lib/**` |
| `npm run test:e2e`      | Playwright (chromium)         |
| `npm run test:e2e:prod` | E2E + SSR en build (wrangler) |
| `npm run test:e2e:ui`   | Modo interactivo              |

### 🎯 Gates compuestos

| Comando                | Para qué                    |
| ---------------------- | --------------------------- |
| `npm run quality`      | lint + typecheck + test:run |
| `npm run quality:full` | + test:e2e                  |

---

## 🗂️ Estructura

> _Organización por features de dominio · no por tipos de archivo._

```
src/
├── 📁 routes/                     TanStack Router file-based
│   ├── __root.tsx                 Providers (QueryClient, Auth, Toaster)
│   ├── index.tsx                  🏠 Home (portada y feed)
│   ├── chollo.$slug.tsx           📄 Detalle
│   ├── explorar.tsx               🔍 Búsqueda
│   ├── alertas.tsx                🔔 Lista
│   ├── categorias.tsx             🏷️ Categorías por pasillos
│   ├── blog.tsx · blog_.$slug.tsx ✍️ Blog
│   ├── publicar.tsx               🙋 Proponer un chollo
│   ├── alertas_.nueva.tsx         🆕 Crear alerta
│   └── admin.*.tsx                🛠️ Panel administración
│
├── 🎨 features/                   Dominios funcionales
│   ├── deals · home · categories · campaigns · store-search
│   ├── blog · comments · submissions
│   ├── auth · alerts · notifications
│   └── admin · telegram · analytics
│
├── 🧩 components/
│   ├── layout/                    Header · Footer · Logo · Drawer · Layout
│   └── ui/                        Primitivos shadcn (no modificar)
│
├── 📡 services/api/               ⚠️ Único cliente HTTP
│   ├── client.ts                  fetchWithAuth + ApiError class
│   ├── deals.ts                   + isDuplicateDealError type guard
│   └── ...                        comments, alerts, notifications, ...
│
├── 🧠 lib/                        Lógica pura (CORE — coverage ≥90%)
│   ├── format.ts                  formatPrice · calculateDiscount · …
│   ├── errors.ts                  errorMessage(unknown → string)
│   ├── constants.ts               DEAL_STATUS_OPTIONS · TEMPERATURE_*
│   ├── query-client.ts            Config TanStack Query
│   └── validation/                deals.ts · alerts.ts (Zod)
│
├── 🪝 hooks/useAuth.tsx           AuthProvider
└── 🔌 integrations/supabase/      Cliente lazy + tipos generados
```

---

## 📜 Reglas de oro

> 🔴 **1.** Toda llamada HTTP pasa por `services/api/`.
> Nunca `fetch` directo, nunca `supabase.from()`.

> 🔴 **2.** Supabase sólo para Auth y Storage desde el cliente.
> Documentado en [ADR-002](../docs/adr/ADR-002-migracion-baas-a-api-gateway.md).

> 🔴 **3.** Validación con Zod en cliente + Pydantic en servidor.
> Doble frontera ([ADR-005](../docs/adr/ADR-005-validacion-doble-frontera.md)).

> 🔴 **4.** TanStack Query para fetching: hooks por feature, sin
> `useEffect + setState` manual.

---

## 🧪 Tests

Vitest con Testing Library para lógica y componentes, y Playwright para los
flujos críticos. Lo que se ejecuta en cada cambio lo define
[`ci.yml`](../.github/workflows/ci.yml).

### 🎯 Threshold automático en `vitest.config.ts`

```ts
"src/lib/**": { lines: 90, functions: 90, branches: 80, statements: 90 }
```

> 🚨 Si el coverage en CORE baja del 90%, **CI rompe**.

📚 Estrategia completa:
[`../docs/project/06-testing-and-quality.md`](../docs/project/06-testing-and-quality.md).

---

## 🚀 Despliegue

La web se sirve como **Cloudflare Worker** (SSR). Workers Builds la compila y
despliega al fusionar en `main`, y genera una *preview* al subir a `develop`.
Las variables `VITE_*` de producción se configuran en el panel de Cloudflare
(Workers Builds), no en un archivo.

📚 Guía completa: [`../docs/project/08-deployment.md`](../docs/project/08-deployment.md).

---

## 📚 Documentación relacionada

| Tema                           | Documento                                                         |
| ------------------------------ | ----------------------------------------------------------------- |
| 📥 **Setup completo del repo** | [`docs/project/02`](../docs/project/02-installation-and-setup.md) |
| 🗂️ **Estructura por features** | [`docs/project/03`](../docs/project/03-project-structure.md)      |
| ⚙️ **Variables de entorno**    | [`docs/project/04`](../docs/project/04-configuration.md)          |
| 🧪 **Tests y coverage**        | [`docs/project/06`](../docs/project/06-testing-and-quality.md)    |
| 🛡️ **Seguridad**               | [`docs/project/07`](../docs/project/07-security.md)               |
| 🚀 **Despliegue**              | [`docs/project/08`](../docs/project/08-deployment.md)             |
| 🔍 **Troubleshooting**         | [`docs/project/09`](../docs/project/09-troubleshooting.md)        |
