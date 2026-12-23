/** SSR en la compilación de producción, sobre el Worker (`playwright.prod.config.ts`).
 *
 *  Los datos los sirve `support/ssr-api.mjs`, que cambia de versión a petición
 *  de la prueba: así se ve si una petición recibe algo guardado de otra. */
import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

const API = `http://localhost:${Number(process.env.SSR_API_PORT) || 9998}`;

async function setState(
  request: APIRequestContext,
  state: { version: string; delayMs?: number; dealDate?: string },
) {
  await request.put(`${API}/__state`, { data: state });
}

async function html(request: APIRequestContext, path: string, headers = {}): Promise<string> {
  const response = await request.get(path, { headers });
  expect(response.status()).toBe(200);
  return response.text();
}

function collectErrors(page: Page): string[] {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (message) => {
    if (message.type() === "error" && /hydrat|React error/i.test(message.text())) {
      errors.push(message.text());
    }
  });
  return errors;
}

/** Peticiones del navegador a la lista de artículos, sin contar las previas de CORS. */
function countPostRequests(page: Page): () => number {
  let count = 0;
  page.on("request", (request) => {
    if (request.method() === "GET" && request.url().includes("/v1/blog/posts?page=1")) count += 1;
  });
  return () => count;
}

// Comparten la versión de los datos de la API simulada.
test.describe.configure({ mode: "default" });

// Los demás specs necesitan la API apagada.
test.afterAll(async ({ request }) => {
  await request.delete(`${API}/__state`);
});

test.describe("Cada petición al servidor usa sus propios datos", () => {
  for (const { path, names } of [
    { path: "/blog", names: ["Articulo"] },
    { path: "/", names: ["Articulo", "Chollo", "Top"] },
  ]) {
    test(`${path}: dos peticiones seguidas dan HTML actual`, async ({ request }) => {
      await setState(request, { version: "alfa" });
      const first = await html(request, path);
      await setState(request, { version: "beta" });
      const second = await html(request, path);

      for (const name of names) {
        expect(first).toContain(`${name} alfa`);
        expect(second).toContain(`${name} beta`);
      }
      expect(second).not.toContain("alfa");
    });
  }

  test("peticiones simultáneas no mezclan sus datos", async ({ request }) => {
    await setState(request, { version: "gamma", delayMs: 300 });
    const terms = ["uno", "dos", "tres", "cuatro"];
    const pages = await Promise.all(terms.map((term) => html(request, `/blog?q=${term}`)));

    pages.forEach((body, index) => {
      for (const term of terms) {
        const title = `Articulo gamma ${term}`;
        if (term === terms[index]) expect(body).toContain(title);
        else expect(body).not.toContain(title);
      }
    });
  });

  test("portadas simultáneas responden todas completas", async ({ request }) => {
    await setState(request, { version: "delta", delayMs: 300 });
    const pages = await Promise.all([1, 2, 3, 4].map(() => html(request, "/")));
    for (const body of pages) expect(body).toContain("Top delta");
  });

  test("el servidor no usa ni devuelve la sesión del visitante", async ({ request }) => {
    await setState(request, { version: "epsilon" });
    const secret = "sesion-de-otra-persona";
    const headers = { Authorization: `Bearer ${secret}`, Cookie: `sb-dummy-auth-token=${secret}` };
    const paths = ["/", "/blog", "/perfil", "/notificaciones", "/favoritos", "/admin"];
    for (const path of paths) {
      expect(await html(request, path, headers)).not.toContain(secret);
      expect(await html(request, path)).not.toContain(secret);
    }
    const received = await (await request.get(`${API}/__requests`)).text();
    expect(received).not.toContain(secret);
    // Los datos de cuenta y del panel solo los pide el navegador.
    expect(received).not.toMatch(/admin|auth\/me|notifications|favorites/);
  });
});

test.describe("Navegador", () => {
  test("vuelve al blog con la caché y sin repetir peticiones", async ({ page, request }) => {
    await setState(request, { version: "zeta" });
    const requests = countPostRequests(page);
    await page.goto("/blog", { waitUntil: "networkidle" });
    await expect(page.getByText("Articulo zeta").first()).toBeVisible();
    // La lista y los destacados ya vienen en el HTML.
    const afterLoad = requests();
    expect(afterLoad).toBe(0);

    await page.locator('.site-nav a[href="/categorias"]').click();
    await expect(page).toHaveURL(/\/categorias$/);
    await setState(request, { version: "eta" });
    await page.goBack();

    // Con el mismo QueryClient, los datos siguen siendo los guardados.
    await expect(page.getByText("Articulo zeta").first()).toBeVisible();
    await page.waitForLoadState("networkidle");
    await expect(page.getByText("Articulo zeta").first()).toBeVisible();
    await expect(page.getByText("Articulo eta")).toHaveCount(0);
    // Como mucho, la del loader de la ruta.
    expect(requests() - afterLoad).toBeLessThanOrEqual(1);
  });

  for (const path of ["/", "/chollo/chollo"]) {
    test(`${path} hidrata sin errores aunque cambie «hace N h»`, async ({ page, request }) => {
      await setState(request, { version: "kappa", dealDate: new Date().toISOString() });
      await page.clock.setFixedTime(Date.now() + 26 * 3_600_000);

      const errors = collectErrors(page);
      await page.goto(path, { waitUntil: "networkidle" });
      await expect(page.getByText("Chollo kappa").first()).toBeVisible();
      expect(errors).toEqual([]);
    });
  }

  for (const colorScheme of ["dark", "light"] as const) {
    for (const path of ["/", "/blog", "/chollo/chollo", "/categorias", "/login"]) {
      test(`${path} hidrata sin errores en tema ${colorScheme}`, async ({ page, request }) => {
        await page.emulateMedia({ colorScheme });
        // Primero una visita con otros datos: el servidor no debe recordarlos.
        await setState(request, { version: "theta" });
        await html(request, path);
        await setState(request, { version: "iota" });

        const errors = collectErrors(page);
        await page.goto(path, { waitUntil: "networkidle" });
        expect(errors).toEqual([]);
      });
    }
  }
});
