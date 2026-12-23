/**
 * Los mismos E2E sobre la compilación de producción servida como Worker
 * (wrangler), más `ssr.spec.ts`, que necesita una API simulada en el servidor.
 */
import { defineConfig, devices } from "@playwright/test";
import base from "./playwright.config";

const PORT = Number(process.env.PLAYWRIGHT_PORT) || 8080;
const API_PORT = Number(process.env.SSR_API_PORT) || 9998;

const SUPABASE_URL = "https://dummy.supabase.co";
// También la leen los specs que simulan una sesión: debe ser la compilada.
process.env.VITE_SUPABASE_URL = SUPABASE_URL;

const chrome = { ...devices["Desktop Chrome"] };

export default defineConfig({
  ...base,
  testIgnore: [],
  // `ssr` va antes y a solas: comparte con el resto la API simulada, que al
  // terminar deja apagada.
  projects: [
    { name: "ssr", testMatch: /ssr\.spec\.ts/, use: chrome },
    {
      name: "chromium",
      testIgnore: /ssr\.spec\.ts/,
      dependencies: ["ssr"],
      use: chrome,
    },
  ],
  webServer: [
    {
      command: "node e2e/support/ssr-api.mjs",
      url: `http://localhost:${API_PORT}/health`,
      reuseExistingServer: false,
      env: { SSR_API_PORT: String(API_PORT) },
    },
    {
      command: `npm run build && npx wrangler dev -c dist/server/wrangler.json --port ${PORT} --inspector-port 0`,
      url: `http://localhost:${PORT}/robots.txt`,
      reuseExistingServer: false,
      timeout: 240_000,
      env: {
        VITE_SUPABASE_URL: SUPABASE_URL,
        VITE_SUPABASE_PUBLISHABLE_KEY: "dummy-anon-key-for-tests",
        VITE_API_URL: `http://localhost:${API_PORT}`,
        WRANGLER_SEND_METRICS: "false",
      },
    },
  ],
});
