/** E2E — «Buscar en otras tiendas» en /explorar (ADR-032), con la API simulada. */
import { expect, test, type Page } from "@playwright/test";

const HEADERS = { "Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "*" };

const AMAZON = {
  status: "ok",
  checked_at: "2026-12-23T09:31:00Z",
  offers: [
    {
      title: "Sony WH-1000XM5 Auriculares inalámbricos con cancelación de ruido y Alexa, negro",
      url: "https://www.amazon.es/dp/B09Y2MYL5C?tag=prueba-21",
      click_token: "ta",
      new_price: "227.00",
      used_price: "199.00",
      image_url: null,
    },
  ],
};
const COOLMOD = {
  store: "awin-1",
  store_name: "Coolmod",
  title: "Sony WH-1000XM5 Auriculares Inalámbricos Negros",
  url: "https://www.awin1.com/pclick.php?p=1",
  click_token: "tc",
  price: "259.94",
  in_stock: true,
  refurbished: false,
  updated_at: "2026-12-22T07:03:00Z",
};
const STORE = {
  key: "awin-1",
  name: "Coolmod",
  status: "ok",
  updated_at: "2026-12-22T07:03:00Z",
};

const DEAL = {
  id: "d1",
  title: "Sony WH-1000XM5",
  slug: "sony",
  image_url: null,
  current_price: 200,
  previous_price: 300,
  discount_percentage: 33,
  temperature: 0,
  published_at: "2026-12-01T10:00:00Z",
  status: "active",
  store: { id: "s", name: "Amazon", slug: "amazon" },
};

async function mockApi(
  page: Page,
  { deals = [] as object[], enabled = true, amazon = AMAZON as object } = {},
) {
  const calls: { search: string[]; click: string[] } = { search: [], click: [] };
  await page.route("**/v1/**", (route) => route.fulfill({ headers: HEADERS, json: [] }));
  await page.route("**/v1/deals/page?**", (route) =>
    route.fulfill({
      headers: HEADERS,
      json: { items: deals, page: 1, page_size: 30, total: deals.length, total_pages: 1 },
    }),
  );
  await page.route("**/v1/store-search/status", (route) =>
    route.fulfill({ headers: HEADERS, json: { enabled } }),
  );
  await page.route("**/v1/store-search", (route) => {
    if (route.request().method() === "POST") calls.search.push(route.request().postData() ?? "");
    return route.fulfill({
      headers: HEADERS,
      json: { query: "sony wh-1000xm5", amazon, stores: [STORE], offers: [COOLMOD] },
    });
  });
  await page.route("**/v1/store-search/click", (route) => {
    if (route.request().method() === "POST") calls.click.push(route.request().postData() ?? "");
    return route.fulfill({ status: 204, headers: HEADERS });
  });
  return calls;
}

const button = (page: Page) => page.getByRole("button", { name: "Buscar en otras tiendas" });

for (const viewport of [
  { width: 375, height: 800 },
  { width: 1280, height: 900 },
]) {
  test(`sin chollos propios busca al pulsar y separa Amazon del resto (${viewport.width}px)`, async ({
    page,
    context,
  }) => {
    await page.setViewportSize(viewport);
    await context.route(/amazon\.es|awin1\.com/, (route) => route.fulfill({ body: "tienda" }));
    const calls = await mockApi(page);
    await page.goto("/explorar?q=sony%20wh-1000xm5");
    await expect(page.getByRole("heading", { name: /no lo tenemos/i })).toBeVisible();
    expect(calls.search).toEqual([]);

    // En móvil el aviso de cookies tapa el botón hasta responder.
    await page.getByRole("button", { name: "Entendido" }).click();
    await button(page).click();
    const amazon = page.getByRole("region", { name: "Amazon" });
    const others = page.getByRole("region", { name: "Otras tiendas" });
    await expect(amazon.getByText(/227/)).toBeVisible();
    await expect(others.getByText(/259,94/)).toBeVisible();
    await expect(others.getByText(/amazon/i)).toHaveCount(0);
    expect(calls.search).toEqual([JSON.stringify({ query: "sony wh-1000xm5" })]);

    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow).toBeLessThanOrEqual(0);

    const popup = page.waitForEvent("popup");
    await amazon.getByRole("link").click();
    expect((await popup).url()).toBe(AMAZON.offers[0].url);
    await expect.poll(() => calls.click.length).toBe(1);
    expect(JSON.parse(calls.click[0]).store).toBe("amazon");
  });
}

test("con chollos propios la opción es discreta y va detrás de ellos", async ({ page }) => {
  await mockApi(page, { deals: [DEAL] });
  await page.goto("/explorar?q=sony");
  await expect(button(page)).toBeVisible();
  await expect(page.getByRole("heading", { name: /no lo tenemos/i })).toHaveCount(0);
  const deal = await page.getByText("Sony WH-1000XM5").first().boundingBox();
  const option = await button(page).boundingBox();
  expect(option!.y).toBeGreaterThan(deal!.y);
});

test("al llegar al tope de Amazon se avisa y siguen las demás tiendas", async ({ page }) => {
  await mockApi(page, { amazon: { status: "limit", checked_at: null, offers: [] } });
  await page.goto("/explorar?q=sony");
  await button(page).click();
  await expect(page.getByText(/límite de consultas a Amazon/i)).toBeVisible();
  await expect(page.getByRole("link", { name: /en Coolmod/ })).toBeVisible();
});

test("sin texto buscado o con la función apagada no se ofrece", async ({ page }) => {
  await mockApi(page);
  await page.goto("/explorar");
  await expect(page.getByText("0 RESULTADOS")).toBeVisible();
  await expect(button(page)).toHaveCount(0);

  await mockApi(page, { enabled: false });
  const status = page.waitForResponse("**/v1/store-search/status");
  await page.goto("/explorar?q=sony");
  await status;
  await expect(page.getByText("0 RESULTADOS")).toBeVisible();
  await expect(button(page)).toHaveCount(0);
});
