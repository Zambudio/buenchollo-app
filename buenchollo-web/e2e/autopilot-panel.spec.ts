import { existsSync, readFileSync } from "node:fs";

import { expect, test } from "@playwright/test";

const localEnv = existsSync(".env") ? readFileSync(".env", "utf8") : "";
const supabaseUrl =
  process.env.VITE_SUPABASE_URL ??
  /^VITE_SUPABASE_URL=(.+)$/m
    .exec(localEnv)?.[1]
    ?.trim()
    .replace(/^['"]|['"]$/g, "");
if (!supabaseUrl) throw new Error("VITE_SUPABASE_URL no está configurado para el E2E");

const userId = "00000000-0000-4000-8000-000000000001";
const jwtPart = (value: object) => Buffer.from(JSON.stringify(value)).toString("base64url");
const accessToken = `${jwtPart({ alg: "HS256", typ: "JWT" })}.${jwtPart({
  sub: userId,
  exp: Math.floor(Date.now() / 1000) + 3600,
  aud: "authenticated",
  role: "authenticated",
})}.${jwtPart({ test: true })}`;

const now = new Date().toISOString();
const status = {
  mode: "off",
  mode_changed_at: now,
  missing: [] as string[],
  interval_minutes: 30,
  start_hour: 8,
  end_hour: 24,
  min_discount: 20,
  min_discount_expensive: 15,
  expensive_from: 300,
  max_discount: 50,
  min_price: 12,
  similar_hours: 24,
  queue_size: 2,
  queue: [
    {
      asin: "B000000001",
      title:
        "Portátil de 15,6 pulgadas con un nombre muy largo para comprobar que la fila no desborda en un móvil estrecho",
      brand: "Lenovo",
      family: "informatica",
      price: 1049.99,
      previous_price: 1399.99,
      discount_pct: 25,
      score: 71.5,
      origin: "returned",
      last_published_at: "2026-12-10T09:05:00Z",
    },
    {
      asin: "B000000002",
      title: "Auriculares inalámbricos",
      brand: "Sony",
      family: "audio",
      price: 99.9,
      previous_price: 149.9,
      discount_pct: 33,
      score: 66,
      origin: "unsent",
      last_published_at: null,
    },
  ],
  published_today: 0,
  last_published_at: null,
  amazon_calls: 210,
  amazon_limit: 600,
  amazon_paused_until: null,
  test_sent: 0,
  test_limit: 10,
  last_discovery_at: now,
  heartbeat_at: now,
  failing_since: null,
  last_failure: null,
  last_failure_at: null,
  filter_days: 7,
  filters: {
    seen: 1200,
    passed: 90,
    filters: [
      { reason: "descuento_bajo", total: 700, only_this: 210 },
      { reason: "marca_no_admitida", total: 420, only_this: 60 },
      { reason: "sin_precio_anterior", total: 260, only_this: 15 },
    ],
  },
  brands: ["Anker", "Lenovo", "Logitech", "Samsung", "Sony", "Xiaomi"],
  custom_brands: false,
};

for (const [name, width, height] of [
  ["móvil", 375, 812],
  ["escritorio", 1280, 900],
] as const) {
  test(`panel de publicación automática en ${name}`, async ({ page }) => {
    test.setTimeout(180_000);
    await page.setViewportSize({ width, height });
    let current = { ...status };
    const modes: string[] = [];
    const doubts = ["no_salio", "sin_confirmar", "dudoso"].map((state, n) => ({
      key: `s-00000000-0000-4000-8000-00000000001${n}`,
      title: `${n} ${status.queue[0].title}`,
      source: "auto",
      state,
      created_at: now,
    }));

    await page.route("**/v1/**", async (route) => {
      const url = new URL(route.request().url());
      if (url.pathname.endsWith("/auth/me")) {
        return route.fulfill({
          json: {
            user_id: userId,
            email: "admin@example.com",
            roles: ["admin"],
            is_admin: true,
            has_profile: true,
            needs_onboarding: false,
            display_name: "Admin",
            avatar_url: null,
            username: "admin",
          },
        });
      }
      if (url.pathname.endsWith("/users/me/profile")) {
        return route.fulfill({
          json: { user_id: userId, display_name: "Admin", bio: "", avatar_url: null },
        });
      }
      if (url.pathname.endsWith("/notifications/unread-count")) {
        return route.fulfill({ json: { count: 0 } });
      }
      if (url.pathname.endsWith("/autopilot/admin/status")) {
        return route.fulfill({ json: current });
      }
      if (url.pathname.endsWith("/autopilot/admin/mode")) {
        const { mode } = route.request().postDataJSON();
        modes.push(mode);
        current = { ...current, mode };
        return route.fulfill({ json: current });
      }
      if (url.pathname.endsWith("/telegram/doubts")) {
        return route.fulfill({ json: doubts });
      }
      if (url.pathname.endsWith("/reviewed")) {
        doubts.shift();
        return route.fulfill({ status: 204 });
      }
      return route.fulfill({ json: [] });
    });

    await page.addInitScript(
      ({ key, token, id }) => {
        localStorage.setItem(
          key,
          JSON.stringify({
            access_token: token,
            refresh_token: "e2e-refresh",
            token_type: "bearer",
            expires_in: 3600,
            expires_at: Math.floor(Date.now() / 1000) + 3600,
            user: {
              id,
              aud: "authenticated",
              role: "authenticated",
              email: "admin@example.com",
              app_metadata: {},
              user_metadata: {},
              created_at: new Date().toISOString(),
            },
          }),
        );
      },
      {
        key: `sb-${new URL(supabaseUrl).hostname.split(".")[0]}-auth-token`,
        token: accessToken,
        id: userId,
      },
    );

    await page.goto("/admin/automatico");
    await expect(page.getByText("Lenovo").first()).toBeVisible({ timeout: 90_000 });

    await expect(page.getByText(/Vuelve a bajar · Última publicación: 10\/12\/26/)).toBeVisible();
    await expect(
      page.getByText("Programado que no salió · Última publicación: nunca"),
    ).toBeVisible();

    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow).toBeLessThanOrEqual(0);
    await page.screenshot({
      path: test.info().outputPath(`panel-${width}.png`),
      fullPage: true,
    });
    expect(modes).toEqual([]);

    // Publicaciones de Telegram por revisar: se ven en todo el panel y se pueden quitar.
    await expect(page.getByRole("heading", { name: /3 publicaciones por revisar/ })).toBeVisible();
    await page.getByRole("button", { name: /Marcar como revisada: 0/ }).click();
    await expect(page.getByRole("heading", { name: /2 publicaciones por revisar/ })).toBeVisible();
  });
}
