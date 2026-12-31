/** El menú lateral ordena las categorías igual que /categorias (TD-71). */
import { screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { CategoriesDrawer } from "@/components/layout/CategoriesDrawer";
import type { CategoryOverview } from "@/services/api/categories";
import { renderWithProviders } from "@/test/utils";

const mocks = vi.hoisted(() => ({
  overview: vi.fn(),
  storesWithDeals: vi.fn(),
}));

vi.mock("@tanstack/react-router", () => ({
  Link: ({
    children,
    to,
    params,
    search: _search,
    ...rest
  }: {
    children: React.ReactNode;
    to: string;
    params?: { slug: string };
    search?: unknown;
  } & React.AnchorHTMLAttributes<HTMLAnchorElement>) => (
    <a href={params ? to.replace("$slug", params.slug) : to} {...rest}>
      {children}
    </a>
  ),
}));

vi.mock("@/hooks/useAuth", () => ({ useAuth: () => ({ user: null }) }));
vi.mock("./AppearanceToggle", () => ({ AppearanceToggle: () => null }));
vi.mock("@/services/api/categories", () => ({
  categoriesService: { overview: mocks.overview },
}));
vi.mock("@/services/api/stores", () => ({
  storesService: { getWithDeals: mocks.storesWithDeals },
}));

function row(overrides: Partial<CategoryOverview> & { id: string }): CategoryOverview {
  return {
    name: overrides.id,
    slug: overrides.id,
    parent_id: null,
    display_order: 0,
    intro: null,
    cover_image_url: null,
    active_count: 0,
    max_discount: null,
    top_deals: [],
    ...overrides,
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  mocks.storesWithDeals.mockResolvedValue([]);
  // Forma real del overview: el recuento del padre ya suma sus subcategorías.
  mocks.overview.mockResolvedValue([
    row({ id: "moviles", name: "Móviles", display_order: 1, active_count: 2 }),
    row({ id: "audio", name: "Audio", display_order: 2, active_count: 5 }),
    row({ id: "auriculares", name: "Auriculares", parent_id: "audio", active_count: 5 }),
    row({ id: "redes", name: "Redes", display_order: 3, active_count: 2 }),
    row({ id: "energia", name: "Energía", active_count: 0, catalog_count: 3 }),
    row({ id: "camaras", name: "Cámaras", display_order: 0, active_count: 0 }),
  ]);
});

describe("CategoriesDrawer", () => {
  it("ordena por chollos activos (empate alfabético) y oculta las vacías y las subcategorías", async () => {
    renderWithProviders(<CategoriesDrawer open onClose={vi.fn()} />);

    const nav = (await screen.findByText("Audio")).closest("nav") as HTMLElement;
    const names = within(nav)
      .getAllByRole("link")
      .filter((link) => link.getAttribute("href")?.startsWith("/categoria/"))
      .map((link) => link.textContent);

    expect(names).toEqual(["Audio", "Móviles", "Redes", "Energía"]);
  });

  it("no pide nada hasta que se abre", () => {
    renderWithProviders(<CategoriesDrawer open={false} onClose={vi.fn()} />);
    expect(mocks.overview).not.toHaveBeenCalled();
  });
});
