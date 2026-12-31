import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import {
  createMemoryHistory,
  createRootRoute,
  createRouter,
  RouterProvider,
} from "@tanstack/react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderWithProviders } from "@/test/utils";

const mocks = vi.hoisted(() => ({
  getPage: vi.fn(),
  stores: vi.fn(),
  categories: vi.fn(),
}));
vi.mock("@/services/api/deals", () => ({
  dealsService: { getPage: mocks.getPage },
  favoritesApi: { getFavorites: vi.fn().mockResolvedValue([]) },
}));
vi.mock("@/services/api/stores", () => ({ storesService: { getAll: mocks.stores } }));
vi.mock("@/services/api/categories", () => ({ categoriesService: { getAll: mocks.categories } }));
vi.mock("@/hooks/useAuth", () => ({ useAuth: () => ({ user: null }) }));
vi.mock("@/components/layout/Layout", () => ({
  Layout: ({ children }: { children: React.ReactNode }) => <main>{children}</main>,
}));
vi.mock("@/features/store-search/StoreSearch", () => ({ StoreSearch: () => null }));

const { Route } = await import("@/routes/explorar");

async function renderAt(url: string) {
  const root = createRootRoute();
  const route = Route.update({
    id: "/explorar",
    path: "/explorar",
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

/** Filtros de la última búsqueda pedida a la API. */
const lastSearch = () => mocks.getPage.mock.lastCall?.[0];
const wait = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));

beforeEach(() => {
  vi.clearAllMocks();
  window.scrollTo = vi.fn() as never;
  mocks.getPage.mockResolvedValue({
    items: [],
    page: 1,
    page_size: 30,
    total: 0,
    total_pages: 1,
  });
  mocks.stores.mockResolvedValue([]);
  mocks.categories.mockResolvedValue([
    { id: "cat-1", slug: "audio", name: "Audio", parent_id: null },
  ]);
});
afterEach(() => vi.useRealTimers());

describe("/explorar", () => {
  it("busca «4070» aunque el router lo lea como número", async () => {
    await renderAt("/explorar?q=4070");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent('"4070"');
    await waitFor(() => expect(lastSearch()).toMatchObject({ search: "4070" }));
  });

  it("enseña también lo que no está en oferta, salvo al pedir un descuento", async () => {
    const router = await renderAt("/explorar?cat=audio");
    await waitFor(() => expect(lastSearch()).toMatchObject({ include_expired: true }));
    await act(() => router.navigate({ to: "/explorar", search: { disc: 20 } } as never));
    await waitFor(() => expect(lastSearch()).toMatchObject({ include_expired: false }));
  });

  it("ignora los parámetros con valores imposibles y conserva el resto", async () => {
    await renderAt("/explorar?q=sony&min=abc&max=-3&disc=500&sort=zzz&page=0");
    await waitFor(() => expect(mocks.getPage).toHaveBeenCalled());
    expect(lastSearch()).toMatchObject({
      search: "sony",
      min_price: undefined,
      max_price: undefined,
      min_discount: undefined,
      sort: "recent",
      page: 1,
    });
  });

  it("al escribir un precio busca una vez y no llena el historial", async () => {
    const router = await renderAt("/explorar?sort=discount");
    await waitFor(() => expect(mocks.getPage).toHaveBeenCalledTimes(1));
    vi.useFakeTimers();
    const min = screen.getByLabelText("Precio mínimo en euros");
    for (const value of ["1", "15", "150", "1500"]) {
      fireEvent.change(min, { target: { value } });
      await wait(100);
    }
    expect(min).toHaveValue(1500);
    expect(mocks.getPage).toHaveBeenCalledTimes(1);

    await wait(500);
    expect(mocks.getPage).toHaveBeenCalledTimes(2);
    expect(lastSearch()).toMatchObject({ min_price: 1500, sort: "discount" });
    expect(router.history.length).toBe(1);
  });

  it("un filtro a medio escribir no se pierde al cambiar otro", async () => {
    await renderAt("/explorar");
    await waitFor(() => expect(mocks.getPage).toHaveBeenCalledTimes(1));
    vi.useFakeTimers();
    fireEvent.change(screen.getByLabelText("Descuento mín. %"), { target: { value: "30" } });
    fireEvent.change(screen.getByLabelText("Ordenar por"), { target: { value: "price_asc" } });
    await wait(500);
    expect(lastSearch()).toMatchObject({ min_discount: 30, sort: "price_asc" });
  });

  it("«Limpiar filtros» descarta también lo que se estaba escribiendo", async () => {
    await renderAt("/explorar");
    await waitFor(() => expect(mocks.getPage).toHaveBeenCalledTimes(1));
    vi.useFakeTimers();
    const max = screen.getByLabelText("Precio máximo en euros");
    fireEvent.change(max, { target: { value: "90" } });
    fireEvent.click(screen.getByRole("button", { name: "LIMPIAR FILTROS" }));
    await wait(500);
    expect(screen.getByLabelText("Precio máximo en euros")).toHaveValue(null);
    expect(lastSearch()).toMatchObject({ max_price: undefined });
  });

  it("los filtros numéricos siguen a la URL", async () => {
    const router = await renderAt("/explorar?max=90");
    expect(screen.getByLabelText("Precio máximo en euros")).toHaveValue(90);
    await act(() => router.navigate({ to: "/explorar", search: { max: 40 } } as never));
    expect(screen.getByLabelText("Precio máximo en euros")).toHaveValue(40);
  });

  it("solo espera a las categorías si la URL filtra por una", async () => {
    let loadCategories = (_: unknown[]) => {};
    mocks.categories.mockReturnValue(new Promise((resolve) => (loadCategories = resolve)));
    const router = await renderAt("/explorar");
    await waitFor(() => expect(mocks.getPage).toHaveBeenCalledTimes(1));

    await act(() => router.navigate({ to: "/explorar", search: { cat: "audio" } } as never));
    expect(mocks.getPage).toHaveBeenCalledTimes(1);
    await act(async () =>
      loadCategories([{ id: "cat-1", slug: "audio", name: "Audio", parent_id: null }]),
    );
    await waitFor(() => expect(lastSearch()).toMatchObject({ category_id: "cat-1" }));
    expect(mocks.getPage).toHaveBeenCalledTimes(2);
  });
});
