/** Carrusel de destacados de la portada del blog, con la API simulada en el navegador.
 * Qué artículos salen lo decide la API (`test_blog_highlights_integration.py`). */
import { expect, test, type Page } from "@playwright/test";

const COVER =
  "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='1600' height='900'%3E%3Crect width='1600' height='900' fill='%23246'/%3E%3C/svg%3E";

function card(slug: string, title = `Artículo ${slug}`) {
  return {
    id: slug,
    title,
    slug,
    excerpt: "Comparativa con lo que hay que mirar antes de comprar.",
    cover_image_url: COVER,
    cover_image_alt: title,
    tags: [],
    is_featured: true,
    published_at: "2026-12-01T20:00:00Z",
    reading_time_minutes: 5,
    category: null,
  };
}

const HIGHLIGHTS = [
  card("d1"),
  card("d2", "Un título bastante más largo que los demás, que en el móvil ocupa varias líneas"),
  card("d3"),
  card("d4"),
];
const LIST = ["l1", "l2", "l3"].map((slug) => card(slug));

/** `highlights: null`: la API anterior, que no conoce el parámetro y manda la lista completa. */
async function mockApi(page: Page, highlights: ReturnType<typeof card>[] | null = HIGHLIGHTS) {
  await page.route("**/v1/blog/categories", (route) => route.fulfill({ json: [] }));
  await page.route("**/v1/blog/posts?**", (route) => {
    const params = new URL(route.request().url()).searchParams;
    const current = Number(params.get("page") ?? 1);
    const separated = params.get("highlights") === "true" && !params.get("search") && highlights;
    return route.fulfill({
      json: {
        items: separated ? LIST : [...(highlights ?? HIGHLIGHTS), ...LIST],
        ...(highlights && { highlights: separated && current === 1 ? highlights : [] }),
        page: current,
        page_size: 12,
        total: 15,
        total_pages: 2,
      },
    });
  });
}

const carousel = (page: Page) => page.getByRole("region", { name: "Artículos destacados" });
const current = (page: Page) => carousel(page).locator("[data-slide]:not([inert])");
const expectCurrent = (page: Page, n: number, timeout?: number) =>
  expect(current(page)).toHaveAttribute("aria-label", `${n} de 4`, { timeout });

async function openBlog(page: Page) {
  await page.goto("/blog");
  await expectCurrent(page, 1, 20_000); // la primera carga espera a que Vite compile
}

test.describe("Carrusel del blog", () => {
  test("flechas, indicadores y teclado cambian de artículo", async ({ page }) => {
    await mockApi(page);
    await openBlog(page);

    await page.getByRole("button", { name: "Artículo destacado siguiente" }).click();
    await expectCurrent(page, 2);
    await page.getByRole("button", { name: "Artículo destacado anterior" }).click();
    await page.getByRole("button", { name: "Artículo destacado anterior" }).click();
    await expectCurrent(page, 4);

    const third = page.getByRole("button", { name: /Ir al artículo 3 de 4/ });
    await third.click();
    await expectCurrent(page, 3);
    await expect(third).toHaveAttribute("aria-current", "true");

    await current(page).getByRole("link").focus();
    await page.keyboard.press("ArrowRight");
    await expectCurrent(page, 4);
    await expect(current(page).getByRole("link")).toBeFocused();
  });

  test("pasa solo y se detiene con el ratón, el teclado y su botón", async ({ page }) => {
    await page.clock.install();
    await mockApi(page);
    await openBlog(page);

    await page.clock.runFor(7500);
    await expectCurrent(page, 2);

    await current(page).hover();
    await page.clock.runFor(20_000);
    await expectCurrent(page, 2);

    await page.mouse.move(0, 0);
    await page.getByLabel("Buscar artículos").focus();
    await page.keyboard.press("Shift+Tab");
    await expect(carousel(page).locator(":focus")).toHaveCount(1);
    await page.clock.runFor(20_000);
    await expectCurrent(page, 2);

    await page.getByLabel("Buscar artículos").focus();
    await page.clock.runFor(7500);
    await expectCurrent(page, 3);
    await expect(page.getByLabel("Buscar artículos")).toBeFocused();

    await page.getByRole("button", { name: "Detener el paso automático" }).click();
    await page.mouse.move(0, 0);
    await page.clock.runFor(20_000);
    await expectCurrent(page, 3);
  });

  test("con movimiento reducido no pasa solo", async ({ page }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.clock.install();
    await mockApi(page);
    await openBlog(page);

    // Menos de una vuelta entera (4 × 7 s): si pasara solo, no estaría otra vez en el primero.
    await page.clock.runFor(10_000);
    await expectCurrent(page, 1);
    await expect(page.getByRole("button", { name: /paso automático/ })).toBeHidden();
    await page.getByRole("button", { name: "Artículo destacado siguiente" }).click();
    await expectCurrent(page, 2);
  });

  test("ningún artículo sale también en la lista, y el carrusel es solo de la portada", async ({
    page,
  }) => {
    await mockApi(page);
    await openBlog(page);
    for (const { slug } of [...HIGHLIGHTS, ...LIST]) {
      await expect(page.locator(`main a[href="/blog/${slug}"]`)).toHaveCount(1);
    }

    await page.goto("/blog?page=2");
    await expect(page.locator('a[href="/blog/l1"]')).toBeVisible();
    await expect(carousel(page)).toHaveCount(0);

    await page.goto("/blog?q=articulo");
    await expect(page.locator('a[href="/blog/d1"]')).toBeVisible();
    await expect(carousel(page)).toHaveCount(0);
  });

  test("con la API anterior sale la lista completa, sin carrusel", async ({ page }) => {
    await mockApi(page, null);
    await page.goto("/blog");
    await expect(page.locator('a[href="/blog/d1"]')).toHaveCount(1);
    await expect(page.locator('a[href="/blog/l3"]')).toBeVisible();
    await expect(carousel(page)).toHaveCount(0);
  });
});

test.describe("Carrusel del blog en el móvil", () => {
  test.use({ viewport: { width: 375, height: 812 }, hasTouch: true, isMobile: true });

  test("se pasa con el dedo, sin saltos de altura ni desplazamiento lateral", async ({ page }) => {
    await mockApi(page);
    await openBlog(page);
    const height = async () => (await carousel(page).boundingBox())!.height;
    const before = await height();

    const box = (await current(page).boundingBox())!;
    const touch = await page.context().newCDPSession(page);
    const y = box.y + 120;
    const at = (x: number) => ({ touchPoints: [{ x, y }] });
    await touch.send("Input.dispatchTouchEvent", { type: "touchStart", ...at(300) });
    for (const x of [260, 200, 140, 80]) {
      await touch.send("Input.dispatchTouchEvent", { type: "touchMove", ...at(x) });
    }
    await touch.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });

    await expectCurrent(page, 2);
    await expect(page).toHaveURL(/\/blog$/);
    expect(await height()).toBe(before);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(375);
  });
});
