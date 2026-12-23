# 🧪 06 · Testing y calidad

> **TL;DR** · **1 903 tests automatizados** (backend 1 216 unitarios + 66 de integración,
> frontend 584 Vitest, 37 E2E; recuento del 2026-12-03). Pirámide unit/integration/E2E. Coverage estratégico
> 100/80/0 con threshold automático en `src/lib/**`. Gates en 3 niveles
> (pre-commit, pre-push, CI).
>
> 📐 La justificación de la estrategia vive en
> [ADR-008](../adr/ADR-008-estrategia-calidad-testing.md).

---

## 📊 Suite total

```
                    ┌──────────────────────────┐
                    │  🎭 E2E (37 tests)       │   12 specs Playwright + chromium
                    └──────────────────────────┘
              ┌──────────────────────────────────┐
              │  🔗 Integración backend (66)     │   pytest -m integration · Postgres real en CI
              └──────────────────────────────────┘
       ┌────────────────────────────────────────────────┐
       │  ⚛️ Unit + RTL (1 800 = 1 216 pytest + 584 vitest) │   corren en CI en cada push
       └────────────────────────────────────────────────┘

  Total: 1 903 tests (recuento 2026-12-03: pytest --collect-only y vitest run)
```

| Cobertura | Valor |
|---|---|
| Backend | 83 % |
| Frontend (global) | 39 % |
| Frontend `src/lib/**` | ≥ 90 % (umbral que rompe el CI) |

Las cifras son una fotografía fechada: la autoridad es `.github/workflows/ci.yml`.

---

## 🚀 Comandos

### 🐍 Backend (`buenchollo-api/`)

```bash
pytest                              # toda la suite (necesita Postgres real para integración)
pytest -q -m "not integration"      # 1 216 tests, rápido, sin BD
pytest app/tests/test_deal_service.py -v   # un fichero concreto
pytest -k "duplicate"               # tests cuyo nombre incluye "duplicate"
```

### ⚛️ Frontend (`buenchollo-web/`)

```bash
npm run test                        # vitest watch (desarrollo)
npm run test:run                    # 584 tests one-shot (81 ficheros)
npm run test:coverage               # + reporte HTML en coverage/
npm run test:e2e                    # 37 tests Playwright en 12 specs (levanta dev server)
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

#### Estado real por archivo

| Archivo | Coverage |
|---|---|
| `src/lib/errors.ts` | **100%** |
| `src/lib/format.ts` | 96.07% |
| `src/lib/validation/deals.ts` | **100%** |
| `src/lib/validation/alerts.ts` | **100%** |
| `src/lib/utils.ts` | **100%** |
| `src/lib/constants.ts` | **100%** |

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
                                                    │   5 jobs:     │
                                                    │   - backend   │
                                                    │   - integration│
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
| 🐍 `backend` | `pytest -m "not integration"` |
| 🔗 `backend-integration` | `pytest -m integration` contra PostgreSQL como servicio |
| ⚛️ `frontend` | typecheck + ESLint + Vitest con coverage threshold |
| 🎭 `e2e` | Playwright chromium con webServer |
| 🛡️ `security-audit` | `pip-audit`, `npm run audit:prod` (npm audit de producción con excepciones fechadas), `gitleaks` |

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
| 🎭 Page Object Model elaborado | Con 12 specs, helpers ad-hoc (`e2e/support/`) siguen siendo más legibles; reconsiderar si crecen mucho |
| 🛠️ Tests E2E completos del admin | OAuth Google requiere mocks complejos |

---

<p align="center">
  <a href="05-development-workflow.md">← Anterior: Flujo de desarrollo</a> ·
  <a href="00-index.md">Índice</a> ·
  <a href="07-security.md">Siguiente: Seguridad →</a>
</p>
