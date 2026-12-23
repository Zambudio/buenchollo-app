/**
 * API simulada para las pruebas del servidor (SSR): los loaders se ejecutan en
 * el Worker, fuera del alcance de `page.route`. Los datos se cambian desde la
 * prueba con PUT /__state y las peticiones recibidas se leen en GET /__requests.
 */
import { createServer } from "node:http";

const PORT = Number(process.env.SSR_API_PORT) || 9998;

const OLD_DATE = "2026-07-01T10:00:00Z";
const DEFAULT_STATE = { version: "v1", delayMs: 0, dealDate: OLD_DATE };

// Apagada (503) salvo mientras corre `ssr.spec.ts`: los demás specs simulan la
// API en el navegador y el servidor no debe darles otros datos.
let state = null;
let requests = [];

const CATEGORY = {
  id: "c1",
  name: "Audio",
  slug: "audio",
  description: null,
  is_active: true,
  sort_order: 0,
};

const post = (title, slug) => ({
  id: slug,
  title,
  slug,
  excerpt: "Resumen del artículo.",
  cover_image_url: null,
  cover_image_alt: null,
  tags: [],
  is_featured: false,
  published_at: "2026-07-01T10:00:00Z",
  updated_at: "2026-07-01T10:00:00Z",
  reading_time_minutes: 5,
  category: CATEGORY,
});

const deal = (title, slug) => ({
  id: slug,
  title,
  slug,
  current_price: 50,
  original_price: 100,
  discount_percentage: 50,
  temperature: 0,
  comments_count: 0,
  status: "active",
  published_at: state.dealDate,
  last_price_check_at: state.dealDate,
  created_at: "2026-07-01T10:00:00Z",
  image_url: null,
  affiliate_url: "https://example.com/p",
  store: { id: "s1", name: "Tienda", slug: "tienda" },
  category: CATEGORY,
});

const page = (items) => ({ items, page: 1, page_size: 12, total: items.length, total_pages: 1 });

/** Cada respuesta lleva la versión vigente y, si hay búsqueda, el texto buscado. */
function respond(path, query) {
  const { version } = state;
  const q = query.get("search");
  const suffix = q ? `${version} ${q}` : version;
  if (path === "/v1/blog/posts") return page([post(`Articulo ${suffix}`, "articulo")]);
  if (path === "/v1/blog/categories") return [CATEGORY];
  if (path === "/v1/deals/page") return page([deal(`Chollo ${version}`, "chollo")]);
  if (path === "/v1/deals/chollo") return deal(`Chollo ${version}`, "chollo");
  if (path === "/v1/deals/weekly-top") return [deal(`Top ${version}`, "top")];
  if (path === "/v1/categories/overview" || path === "/v1/categories") return [];
  return undefined;
}

createServer(async (req, res) => {
  const url = new URL(req.url ?? "/", "http://localhost");
  const origin = req.headers.origin ?? "*";
  res.setHeader("Access-Control-Allow-Origin", origin);
  res.setHeader("Access-Control-Allow-Credentials", "true");
  res.setHeader("Access-Control-Allow-Headers", "content-type, authorization");
  res.setHeader("Access-Control-Allow-Methods", "GET, POST, PUT, PATCH, DELETE");
  const json = (status, body) => {
    res.writeHead(status, { "Content-Type": "application/json" });
    res.end(JSON.stringify(body));
  };

  if (req.method === "OPTIONS") return json(200, {});
  if (url.pathname === "/__state" && req.method === "PUT") {
    let body = "";
    for await (const chunk of req) body += chunk;
    state = { ...DEFAULT_STATE, ...JSON.parse(body) };
    requests = [];
    return json(200, state);
  }
  if (url.pathname === "/__state" && req.method === "DELETE") {
    state = null;
    return json(200, {});
  }
  if (url.pathname === "/__requests") return json(200, requests);
  if (url.pathname === "/health") return json(200, {});

  requests.push({
    path: url.pathname + url.search,
    authorization: req.headers.authorization ?? null,
    cookie: req.headers.cookie ?? null,
    browser: Boolean(req.headers.origin),
  });
  const body = state ? respond(url.pathname, url.searchParams) : undefined;
  if (state?.delayMs) await new Promise((resolve) => setTimeout(resolve, state.delayMs));
  // Lo no simulado responde como una API caída, igual que en los E2E sin API.
  return body === undefined ? json(503, { detail: "No simulado" }) : json(200, body);
}).listen(PORT, () => console.log(`API simulada en http://localhost:${PORT}`));
