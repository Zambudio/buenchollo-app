/** E2E1 — Home pública (smoke + estructura).
 *
 *  Por qué no testamos las cards renderizadas: TanStack Start hace SSR de
 *  los datos en el servidor de Node, fuera del alcance de `page.route`.
 *  Reproducir aquí el backend completo o stubear el SSR sería más coste
 *  que valor para la fase actual.
 *
 *  En su lugar verificamos que la página responde, que el chrome de la
 *  app está presente, y que los CTA principales son accesibles. La
 *  corrección del contenido dinámico se cubre con los integration tests
 *  de Vitest (DealCard.test.tsx) y manualmente vía docs/guides/SMOKE-TEST.md.
 */
import { expect, test } from "@playwright/test";

test.describe("Home pública", () => {
  test("la página responde 200 y carga el shell", async ({ page }) => {
    const response = await page.goto("/");
    expect(response?.status()).toBe(200);
  });

  test("el header muestra el logo BuenChollo Tech", async ({ page }) => {
    await page.goto("/");
    // El logo es un Link a "/" con el texto "BuenChollo Tech" renderizado en
    // varios elementos. Usar getByText con regex tolerante a fragmentos.
    await expect(page.getByText(/BuenChollo\s*Tech/i).first()).toBeVisible();
  });

  test("el header tiene un buscador identificado por su input id", async ({ page }) => {
    await page.goto("/");
    await expect(page.locator("input#header-search")).toBeVisible();
  });

  test("hay botón para abrir el drawer de categorías", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByRole("button", { name: /abrir menú de categorías/i })).toBeVisible();
  });

  test("el dibujo del hero no pisa el texto ni desborda de 320 a 1920 px", async ({ page }) => {
    await page.goto("/");
    const art = page.locator(".home-hero-art");
    await expect(art).toHaveJSProperty("complete", true);
    for (const width of [320, 360, 390, 420, 421, 640, 767, 768, 1024, 1280, 1920]) {
      await page.setViewportSize({ width, height: 900 });
      const overlap = await page.evaluate(() => {
        const a = document.querySelector(".home-hero-art")!.getBoundingClientRect();
        return [...document.querySelectorAll(".home-hero-copy > *")].some((el) => {
          const b = el.getBoundingClientRect();
          return a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
        });
      });
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      );
      expect({ width, overlap, overflow }).toEqual({ width, overlap: false, overflow: 0 });
    }
  });
});
