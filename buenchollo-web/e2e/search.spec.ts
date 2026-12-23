/** E2E2 — Búsqueda desde la URL en /explorar.
 *
 *  Nota: el form del header tiene un `value` controlado por React que en
 *  combinación con SSR y modo Desktop hace que los eventos sintetizados
 *  por Playwright no actualicen el state a tiempo. Reproducir un flujo
 *  estable de escritura + submit aquí añade brittleness sin valor, así
 *  que probamos lo que realmente importa: que `/explorar?q=...` carga y
 *  refleja el filtro. La interacción de escritura está cubierta en los
 *  integration tests de Vitest.
 */
import { expect, test } from "@playwright/test";

test.describe("Búsqueda en /explorar", () => {
  test("la ruta /explorar?q=monitor responde y conserva el query string", async ({ page }) => {
    const response = await page.goto("/explorar?q=monitor");
    expect(response?.status()).toBe(200);
    await expect(page).toHaveURL(/q=monitor/);
  });

  test("el buscador del header tiene id estable para selectores", async ({ page }) => {
    await page.goto("/explorar");
    await expect(page.locator("input#header-search")).toBeVisible();
  });

  for (const [status, visible, hidden] of [
    [429, /Espera un momento/, /SIN RESULTADOS/],
    [200, /SIN RESULTADOS/, /Espera un momento/],
  ] as const) {
    test(`con un ${status} sin fichas distingue límite de búsquedas y catálogo vacío`, async ({
      page,
    }) => {
      const headers = { "Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "*" };
      await page.route("**/v1/**", (route) => route.fulfill({ headers, json: [] }));
      await page.route("**/v1/deals/page?**", (route) =>
        route.fulfill({
          status: route.request().method() === "OPTIONS" ? 200 : status,
          headers,
          json:
            status === 429
              ? { detail: "Has excedido el límite de peticiones." }
              : { items: [], page: 1, page_size: 30, total: 0, total_pages: 1 },
        }),
      );
      await page.goto("/explorar?q=monitor");
      await expect(page.getByText(visible)).toBeVisible();
      await expect(page.getByText(hidden)).toHaveCount(0);
      await expect(page.getByText("0 RESULTADOS")).toHaveCount(status === 429 ? 0 : 1);
    });
  }
});
