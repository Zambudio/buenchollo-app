import { screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { notificationsApi } from "@/services/api/notifications";
import { renderWithProviders } from "@/test/utils";

const mocks = vi.hoisted(() => ({ auth: { user: { id: "u1" } as unknown, loading: false } }));

vi.mock("@tanstack/react-router", () => ({
  createFileRoute: () => (options: Record<string, unknown>) => ({
    options,
    useParams: () => ({ groupId: "g-1" }),
  }),
  useNavigate: () => vi.fn(),
  Link: ({ children, to }: { children: React.ReactNode; to: string }) => (
    <a href={to}>{children}</a>
  ),
}));
vi.mock("@/components/layout/Layout", () => ({
  Layout: ({ children }: { children: React.ReactNode }) => <main>{children}</main>,
}));
vi.mock("@/hooks/useAuth", () => ({ useAuth: () => mocks.auth }));
vi.mock("@/features/deals/components/DealCard", () => ({
  DealCard: ({ deal, isFavorite }: { deal: { title: string }; isFavorite: boolean }) => (
    <article>{`${deal.title}${isFavorite ? " ♥" : ""}`}</article>
  ),
}));
vi.mock("@/services/api/notifications", () => ({ notificationsApi: { groupedDeals: vi.fn() } }));
vi.mock("@/services/api/deals", () => ({
  favoritesApi: { getFavorites: vi.fn().mockResolvedValue([{ id: "1" }]) },
}));

const { Route } = await import("@/routes/notificaciones_.$groupId");
const GroupPage = Route.options.component as React.ComponentType;
const groupedDeals = vi.mocked(notificationsApi.groupedDeals);

beforeEach(() => {
  vi.clearAllMocks();
});

describe("Chollos de un aviso agrupado", () => {
  it("enseña sus chollos en el orden en que llegan", async () => {
    groupedDeals.mockResolvedValue([
      { id: "2", title: "Monitor" },
      { id: "1", title: "Teclado" },
    ] as never);
    renderWithProviders(<GroupPage />);
    await screen.findByText("Teclado ♥");
    const cards = screen.getAllByRole("article");
    expect(cards.map((card) => card.textContent)).toEqual(["Monitor", "Teclado ♥"]);
    expect(groupedDeals).toHaveBeenCalledWith("g-1");
  });

  it("si ya no queda ninguno a la vista, lo dice y lleva a las notificaciones", async () => {
    groupedDeals.mockResolvedValue([]);
    renderWithProviders(<GroupPage />);
    expect(await screen.findByText(/ya no están disponibles/i)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /notificaciones/i })).toHaveAttribute(
      "href",
      "/notificaciones",
    );
  });

  it("si falla la carga no dice que no hay chollos", async () => {
    groupedDeals.mockRejectedValue(new Error("caída"));
    renderWithProviders(<GroupPage />);
    expect(await screen.findByRole("alert")).toHaveTextContent(/no se pudieron cargar/i);
    expect(screen.queryByText(/ya no están disponibles/i)).not.toBeInTheDocument();
  });
});
