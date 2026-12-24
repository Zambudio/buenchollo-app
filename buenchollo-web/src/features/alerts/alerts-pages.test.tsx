import { fireEvent, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { toast } from "sonner";
import { alertsApi, type Alert } from "@/services/api/alerts";
import { buildTestQueryClient, renderWithProviders } from "@/test/utils";

const mocks = vi.hoisted(() => ({ nav: vi.fn(), auth: { user: null as unknown, loading: false } }));

vi.mock("@tanstack/react-router", () => ({
  createFileRoute: () => (options: Record<string, unknown>) => ({ options }),
  useNavigate: () => mocks.nav,
  Link: ({ children }: { children: React.ReactNode }) => <a>{children}</a>,
}));
vi.mock("@/components/layout/Layout", () => ({
  Layout: ({ children }: { children: React.ReactNode }) => <main>{children}</main>,
}));
vi.mock("@/hooks/useAuth", () => ({ useAuth: () => mocks.auth }));
vi.mock("@/services/api/alerts", () => ({
  alertsApi: { list: vi.fn(), create: vi.fn(), delete: vi.fn(), toggle: vi.fn() },
}));
vi.mock("@/services/api/categories", () => ({
  categoriesService: { getAll: vi.fn().mockResolvedValue([]) },
}));
vi.mock("@/services/api/stores", () => ({
  storesService: { getAll: vi.fn().mockResolvedValue([]) },
}));
vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn() } }));

const { Route: ListRoute } = await import("@/routes/alertas");
const { Route: NewRoute } = await import("@/routes/alertas_.nueva");
const AlertsPage = ListRoute.options.component as React.ComponentType;
const NewAlertPage = NewRoute.options.component as React.ComponentType;

const KEY = ["alerts", "list"];
const alert = { id: "a1", name: "Portátil", keyword: "portatil", is_active: true } as Alert;

/** Caché con la lista que dejó «Alertas recomendadas» en una ficha. */
function cachedClient() {
  const queryClient = buildTestQueryClient();
  queryClient.setDefaultOptions({ queries: { retry: false, staleTime: 30_000 } });
  queryClient.setQueryData(KEY, [alert]);
  return queryClient;
}

beforeEach(() => {
  vi.clearAllMocks();
  mocks.auth = { user: { id: "u1" }, loading: false };
  vi.mocked(alertsApi.list).mockResolvedValue([alert]);
  vi.spyOn(window, "confirm").mockReturnValue(true);
});

describe("Mis alertas", () => {
  it("borrar una alerta la quita también de la lista compartida", async () => {
    const queryClient = cachedClient();
    renderWithProviders(<AlertsPage />, { queryClient });
    const button = await screen.findByRole("button", { name: "Eliminar alerta" });
    vi.mocked(alertsApi.delete).mockResolvedValue(undefined);
    vi.mocked(alertsApi.list).mockResolvedValue([]);
    fireEvent.click(button);
    await waitFor(() => expect(queryClient.getQueryData(KEY)).toEqual([]));
    expect(screen.queryByText("Portátil")).not.toBeInTheDocument();
  });

  it("pausar una alerta la cambia también en la lista compartida", async () => {
    const paused = { ...alert, is_active: false };
    const queryClient = cachedClient();
    renderWithProviders(<AlertsPage />, { queryClient });
    const button = await screen.findByRole("button", { name: "Pausar alerta" });
    vi.mocked(alertsApi.toggle).mockResolvedValue(paused);
    vi.mocked(alertsApi.list).mockResolvedValue([paused]);
    fireEvent.click(button);
    await waitFor(() => expect(queryClient.getQueryData(KEY)).toEqual([paused]));
    expect(await screen.findByRole("button", { name: "Activar alerta" })).toBeInTheDocument();
  });

  it("pide la lista al entrar aunque la caché sea reciente", async () => {
    vi.mocked(alertsApi.list).mockResolvedValue([{ ...alert, name: "Monitor" }]);
    renderWithProviders(<AlertsPage />, { queryClient: cachedClient() });
    expect(await screen.findByText("Monitor")).toBeInTheDocument();
  });

  it("avisa si no se puede cargar la lista", async () => {
    vi.mocked(alertsApi.list).mockRejectedValue(new Error("sin red"));
    renderWithProviders(<AlertsPage />);
    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith("No se pudieron cargar las alertas"),
    );
  });

  it("sin sesión no pide la lista y manda a iniciar sesión", () => {
    mocks.auth = { user: null, loading: false };
    renderWithProviders(<AlertsPage />);
    expect(alertsApi.list).not.toHaveBeenCalled();
    expect(mocks.nav).toHaveBeenCalledWith(expect.objectContaining({ to: "/login" }));
  });
});

describe("Nueva alerta", () => {
  it("crear una alerta caduca la lista compartida", async () => {
    vi.mocked(alertsApi.create).mockResolvedValue(alert);
    const queryClient = cachedClient();
    const { container } = renderWithProviders(<NewAlertPage />, { queryClient });
    fireEvent.click(screen.getByRole("button", { name: "steam deck" }));
    fireEvent.submit(container.querySelector("form")!);
    await waitFor(() => expect(mocks.nav).toHaveBeenCalledWith({ to: "/alertas" }));
    expect(alertsApi.create).toHaveBeenCalled();
    expect(queryClient.getQueryState(KEY)?.isInvalidated).toBe(true);
  });
});
