# 🧪 06 · Testing y calidad

> **TL;DR** · Pytest (unitarios y de integración con Postgres), Vitest y
> Playwright. Cobertura estratégica 100/80/0, con umbral automático en
> `src/lib/**`. Controles en 3 niveles (pre-commit, pre-push, CI). Qué se
> ejecuta y si pasa lo dice la CI (`.github/workflows/ci.yml`); aquí no se
> apuntan cifras, porque caducan.
>
> 📐 La justificación de la estrategia vive en
> [ADR-008](../adr/ADR-008-estrategia-calidad-testing.md).

---

## 📊 Suite total

| Capa | Herramienta | Dónde corre |
|---|---|---|
| Unitarios backend | `pytest -m "not integration"`, sin BD | CI |
| Integración backend | `pytest -m integration`, con Postgres | CI (Postgres 16 desechable) |
| Unitarios y componentes web | Vitest + Testing Library | pre-push y CI |
| E2E | Playwright (chromium), en desarrollo y sobre la compilación de producción | CI |
| Pasarela de WhatsApp | `npm test` en `whatsapp-gateway/` | CI |
| Mensajero de Telegram | `telegram-mensajero.yml` | CI, si cambia |

`src/lib/**` tiene un umbral de cobertura del 90 % que rompe la CI.

---

## 🚀 Comandos

### 🐍 Backend (`buenchollo-api/`)

```bash
pytest                              # toda la suite (la integración se salta si DATABASE_URL no es local)
pytest -q -m "not integration"      # unitarios, rápido, sin BD
pytest app/tests/test_deal_service.py -v   # un fichero concreto
pytest -k "duplicate"               # tests cuyo nombre incluye "duplicate"
```

### ⚛️ Frontend (`buenchollo-web/`)

```bash
npm run test                        # vitest watch (desarrollo)
npm run test:run                    # una pasada
npm run test:coverage               # + reporte HTML en coverage/
npm run test:e2e                    # Playwright (levanta dev server)
npm run test:e2e:prod               # los mismos + ssr.spec.ts sobre la compilación de producción (wrangler)
npm run test:e2e:prod -- ssr        # solo el SSR: datos por petición, caché del navegador e hidratación
npm run test:e2e:ui                 # modo UI interactivo
npx playwright show-report          # último HTML report
```

### 🙋 Propuestas de usuarios — suites y estrés

| Suite | Qué cubre |
|---|---|
| Backend unit (`test_submission_*`, `test_affiliate_links`, `test_rate_limit`, `test_ssrf_allowlist`, `test_config_affiliate_tag`) | Check-link, creación, imágenes, notificador, revisión, reescritores, rate limit por usuario, SSRF, tag obligatorio |
| Backend integración (`test_submission_repository_integration`, `test_submission_review_http_integration`) | SQL real del repositorio y aprobar/rechazar por HTTP. El de HTTP **se salta** si `DATABASE_URL` apunta a Supabase (el endpoint hace commit): solo corre en BD desechable (CI) |
| Frontend (`features/submissions/**`, `lib/validation/submissions`) | Formulario, subida/pegado de imágenes, `/mis-chollos`, cola admin, precios con separadores españoles |
| E2E (`e2e/community-submission.spec.ts`, `e2e/admin-submissions.spec.ts`) | Flujo usuario y moderación admin, escritorio y móvil, con la API mockeada |

Estrés (`buenchollo-api/scripts/stress_submissions.py`): lanza 4 escenarios (50 check-link
concurrentes, 20 creaciones del mismo producto, 30 subidas de PNG, ráfaga sobre los
límites) y limpia lo que crea. Necesita 5 access tokens de **usuarios de prueba no admin
con perfil completo** (`--token-file`) y el `.env` del backend.

> ⚠️ **No ejecutar contra producción sin usuarios de prueba** dedicados: crea propuestas
> reales, dispara correos al admin y sube imágenes a Storage de la BD compartida. Los
> usuarios de prueba deben borrarse después con todos sus datos.

### 🎯 Gates compuestos

```bash
npm run quality                     # lint + typecheck + test:run (pre-commit/pre-push)
npm run quality:full                # + test:e2e (gate completo)
```

---

## 🎯 Coverage estratégico — `100/80/0`

<table>
<thead>
<tr><th>Tier</th><th>% objetivo</th><th>Qué entra</th></tr>
</thead>
<tbody>
<tr>
  <td>🔴 <strong>CORE</strong></td>
  <td>90–100%</td>
  <td>Funciones puras: validaciones, cálculos, type guards, transformaciones críticas</td>
</tr>
<tr>
  <td>🟡 <strong>IMPORTANT</strong></td>
  <td>~80%</td>
  <td>Componentes visibles, formularios, flujos de navegación</td>
</tr>
<tr>
  <td>⚫ <strong>INFRASTRUCTURE</strong></td>
  <td>0%</td>
  <td>Tipos, constantes, configs, código generado, primitivos shadcn</td>
</tr>
</tbody>
</table>

### 🔴 CORE — threshold automático

En `vitest.config.ts`:

```ts
thresholds: {
  "src/lib/**": { lines: 90, functions: 90, branches: 80, statements: 90 },
}
```

> 🚨 Si baja, CI rompe.

### ⚫ INFRASTRUCTURE — excluido

`vitest.config.ts → coverage.exclude`:

```
src/routeTree.gen.ts                   (TanStack auto-generated)
src/router.tsx
src/integrations/supabase/types.ts     (Supabase CLI generated)
src/components/ui/**                   (shadcn primitives)
src/lib/query-client.ts                (config sin lógica)
**/*.config.*
vitest.setup.ts
```

---

## 📝 Convenciones de tests

### 🅰️🅰️🅰️ AAA — Arrange, Act, Assert

```ts
it("rechaza title con menos de 3 caracteres", () => {
  // Arrange
  const input = { ...valido, title: "ab" };

  // Act
  const result = dealFormSchema.safeParse(input);

  // Assert
  expect(result.success).toBe(false);
  if (!result.success) {
    expect(result.error.issues[0]?.message).toBe("Mínimo 3 caracteres");
  }
});
```

### 👤 User-centric (Testing Library)

> 💡 Prioridad de queries:

```
1️⃣  getByRole         ← primer recurso
2️⃣  getByLabelText    ← formularios
3️⃣  getByText         ← contenido visible
4️⃣  getByTestId       ← último recurso
```

### 🖱️ userEvent en vez de fireEvent

```ts
const user = userEvent.setup();
await user.click(screen.getByRole("button", { name: /guardar/i }));
```

### 🪝 Mocks con `vi.hoisted`

Para que `vi.mock(...)` (que se hoistea al top del módulo) pueda
referenciar variables:

```ts
const mocks = vi.hoisted(() => ({
  useAuth: vi.fn(),
  toast: { error: vi.fn() },
}));

vi.mock("@/hooks/useAuth", () => ({ useAuth: mocks.useAuth }));
vi.mock("sonner", () => ({ toast: mocks.toast }));
```

### 🐘 Tests de integración del backend

Marcados con `pytestmark = pytest.mark.integration` a nivel de módulo.

Corren en un job separado del CI con PostgreSQL 16 como servicio. El esquema de
prueba se crea desde los modelos ORM mediante `scripts/create_test_schema.py`;
el job unitario sigue usando `pytest -m "not integration"` para mantener rápido
el feedback. El smoke manual previo a un release está en
[`docs/guides/SMOKE-TEST.md`](../guides/SMOKE-TEST.md).

---

## 🚪 Quality gates

```
                 git commit                              git push
                     │                                      │
                     ▼                                      ▼
             ┌───────────────┐                      ┌───────────────┐
             │ 🪝 Pre-commit │                      │ 🪝 Pre-push   │
             │  (Husky)      │                      │  (Husky)      │
             │  ~10s         │                      │  ~3s          │
             │  lint + tsc   │                      │  vitest run   │
             └───────────────┘                      └───────────────┘
                                                            │
                                                            ▼
                                                    ┌───────────────┐
                                                    │ ⚙️ CI         │
                                                    │   jobs:       │
                                                    │   - backend   │
                                                    │   - integración│
                                                    │   - imagen    │
                                                    │   - whatsapp  │
                                                    │   - frontend  │
                                                    │   - e2e       │
                                                    │   - security  │
                                                    └───────────────┘
```

### 🪝 Pre-commit (Husky, ~10s)

```sh
npm run lint && npm run typecheck
```

### 🪝 Pre-push (Husky, ~3s)

```sh
npm run test:run
```

### 🚨 Bypass legítimo

> Sólo en emergencia con justificación en el mensaje del commit:

```bash
git commit --no-verify -m "fix(prod): rollback urgente — bypass gate"
git push --no-verify
```

### ⚙️ CI — `.github/workflows/ci.yml`

| Job | Comprueba |
|---|---|
| 🐍 `backend` | `ruff check` y `pytest -m "not integration"` |
| 🔗 `backend-integration` | `pytest -m integration` contra PostgreSQL como servicio |
| 🐳 `backend-image` | que la imagen Docker de la API se construye |
| 💬 `whatsapp-gateway` | tests de la pasarela y construcción de su imagen |
| ⚛️ `frontend` | typecheck + ESLint + Vitest con coverage threshold |
| 🎭 `e2e` | Playwright chromium con webServer, y otra vez sobre la compilación de producción (`test:e2e:prod`) |
| 🛡️ `security-audit` | `pip-audit`, `npm run audit:prod` (npm audit de producción con excepciones fechadas), `gitleaks` |

La CI corre al subir a `main` o `develop` y en las PR a cualquiera de las dos. Aparte están
`telegram-mensajero.yml` y `uptime.yml` (vigila que la web y la API respondan).

> 🚨 Si **cualquier job** falla, el commit aparece rojo y no se debe mergear.

---

## 📊 Métricas accionables

Tres tiers documentados con umbrales verde/amarillo/rojo:

| Tier | Frecuencia | Métricas |
|---|---|---|
| 🟢 **T1** | Cada PR / día | Test SR, Build SR, Lint errors, E2E pasando |
| 🟡 **T2** | Por hito / release | Duración suite, duración CI, MTTR fallo CI |
| 🔵 **T3** | Mensual / pre-release | CORE coverage, TODO/FIXME en `src/`, smells críticos, deps desactualizadas |

> 📚 Umbrales y justificación en
> [ADR-008](../adr/ADR-008-estrategia-calidad-testing.md).

---

## 📋 Deuda asumida (documentada)

| Item | Por qué se asume |
|---|---|
| 📷 Visual regression (`toHaveScreenshot`) | Brittleness sin valor en una UI que aún itera |
| 🎭 Page Object Model elaborado | Los helpers ad-hoc (`e2e/support/`) siguen siendo más legibles; reconsiderar si crecen mucho |
| 🛠️ Tests E2E completos del admin | OAuth Google requiere mocks complejos |

---

<p align="center">
  <a href="05-development-workflow.md">← Anterior: Flujo de desarrollo</a> ·
  <a href="00-index.md">Índice</a> ·
  <a href="07-security.md">Siguiente: Seguridad →</a>
</p>
