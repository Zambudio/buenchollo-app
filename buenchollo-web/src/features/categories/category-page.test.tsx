import { act, screen, waitFor, within } from "@testing-library/react";
import {
  createMemoryHistory,
  createRootRoute,
  createRouter,
  RouterProvider,
} from "@tanstack/react-router";
import { beforeEach, expect, it, vi } from "vitest";
import { renderWithProviders } from "@/test/utils";

const mocks = vi.hoisted(() => ({ overview: vi.fn(), search: vi.fn() }));
vi.mock("@/services/api/categories", () => ({ categoriesService: { overview: mocks.overview } }));
vi.mock("@/services/api/deals", () => ({
  dealsService: { search: mocks.search },
  favoritesApi: {},
}));
vi.mock("@/hooks/useAuth", () => ({ useAuth: () => ({ user: null }) }));
vi.mock("@/components/layout/Layout", () => ({
  Layout: ({ children }: { children: React.ReactNode }) => <main>{children}</main>,
}));

const { Route } = await import("@/routes/categoria.$slug");

const category = (counts: { active_count: number; catalog_count?: number }) => ({
  id: "cat-1",
  name: "Audio",
  slug: "audio",
  parent_id: null,
  display_order: 0,
  intro: null,
  cover_image_url: null,
  max_discount: null,
  top_deals: [],
  ...counts,
});
const deal = (title: string, status: string, current_price: number) => ({
  id: title,
  slug: title,
  title,
  status,
  current_price,
  previous_price: null,
  discount_percentage: null,
  image_url: null,
  temperature: 0,
  published_at: "2026-12-20T10:00:00Z",
  last_price_check_at: new Date().toISOString(),
  store: { id: "s", name: "Amazon", slug: "amazon" },
});

async function renderAt(url: string) {
  const root = createRootRoute();
  const route = Route.update({
    id: "/categoria/$slug",
    path: "/categoria/$slug",
    getParentRoute: () => root,
  } as never);
  const router = createRouter({
    routeTree: root.addChildren([route as never]),
    history: createMemoryHistory({ initialEntries: [url] }),
  });
  await router.load();
  renderWithProviders(<RouterProvider router={router as never} />);
  await screen.findByRole("heading", { level: 1 });
  return router;
}

beforeEach(() => {
  vi.clearAllMocks();
  window.scrollTo = vi.fn() as never;
  Element.prototype.scrollIntoView = vi.fn();
  mocks.overview.mockResolvedValue([category({ active_count: 1, catalog_count: 90 })]);
  mocks.search.mockImplementation(async ({ offset }: { offset: number }) =>
    offset === 0
      ? [deal("Altavoz", "active", 40), deal("Barra", "expired", 9)]
      : [deal("Casco", "expired", 5)],
  );
});

it("lista lo que está en oferta y detrás el resto, con contadores y «desde» solo de ofertas", async () => {
  await renderAt("/categoria/audio");
  expect(mocks.search).toHaveBeenCalledWith(
    expect.objectContaining({ category_id: "cat-1", include_expired: true, limit: 48, offset: 0 }),
  );
  expect(screen.getByText(/1 chollo activo y 89 productos que ahora no están/)).toBeVisible();
  expect(within(screen.getByRole("banner")).getByText("40 €")).toBeVisible();
  expect(screen.getByText("Barra")).toBeVisible();
});

it("se pagina con enlaces rastreables", async () => {
  const router = await renderAt("/categoria/audio");
  const next = screen.getByRole("link", { name: "Ir a la página 2" });
  expect(next).toHaveAttribute("href", "/categoria/audio?page=2");
  await act(async () => next.click());
  expect(await screen.findByText("Casco")).toBeVisible();
  await waitFor(() => expect(router.state.location.search).toEqual({ page: 2 }));
});

it("una página que ya no existe enseña la última", async () => {
  await renderAt("/categoria/audio?page=9");
  expect(mocks.search).toHaveBeenCalledWith(expect.objectContaining({ offset: 48 }));
  expect(await screen.findByText("Casco")).toBeVisible();
});

it("con una API anterior, sin `catalog_count`, los textos son los de siempre", async () => {
  mocks.overview.mockResolvedValue([category({ active_count: 1 })]);
  await renderAt("/categoria/audio");
  expect(screen.getByRole("heading", { name: "Todos los chollos de Audio" })).toBeVisible();
});
