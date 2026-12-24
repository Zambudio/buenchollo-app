import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { renderWithProviders } from "@/test/utils";
import { ApiError } from "@/services/api/client";
import type { AutopilotStatus } from "@/services/api/autopilot";
import { AutopilotPanel } from "./AutopilotPanel";

const mocks = vi.hoisted(() => ({
  status: vi.fn(),
  setMode: vi.fn(),
  setBrands: vi.fn(),
  success: vi.fn(),
  error: vi.fn(),
}));
vi.mock("@/services/api/autopilot", () => ({ autopilotApi: mocks }));
vi.mock("sonner", () => ({ toast: { success: mocks.success, error: mocks.error } }));

const base: AutopilotStatus = {
  mode: "off",
  mode_changed_at: null,
  missing: [],
  interval_minutes: 30,
  start_hour: 8,
  end_hour: 24,
  min_discount: 20,
  min_discount_expensive: 15,
  expensive_from: 300,
  max_discount: 50,
  min_price: 12,
  similar_hours: 24,
  queue_size: 1,
  queue: [
    {
      asin: "B0ABCDE123",
      title: "LG UltraGear 27GS60F",
      brand: "LG",
      family: "informatica",
      price: 99,
      previous_price: 149,
      discount_pct: 34,
      score: 50,
      origin: "search",
      last_published_at: null,
    },
  ],
  published_today: 3,
  last_published_at: null,
  amazon_calls: 120,
  amazon_limit: 600,
  amazon_paused_until: null,
  test_sent: 0,
  test_limit: 10,
  last_discovery_at: null,
  heartbeat_at: null,
  failing_since: null,
  last_failure: null,
  last_failure_at: null,
  filter_days: 7,
  filters: {
    seen: 200,
    passed: 20,
    filters: [{ reason: "marca_no_admitida", total: 90, only_this: 40 }],
  },
  brands: ["LG*", "Trust"],
  custom_brands: false,
};

beforeEach(() => {
  vi.clearAllMocks();
  mocks.status.mockResolvedValue(base);
  mocks.setMode.mockImplementation(async (mode) => ({ ...base, mode }));
  mocks.setBrands.mockImplementation(async (brands) => ({
    ...base,
    brands: brands ?? base.brands,
    custom_brands: brands !== null,
  }));
});

const mode = (name: RegExp) => screen.findByRole("button", { name });

describe("AutopilotPanel", () => {
  it("muestra el modo, la cola y lo que descarta cada filtro", async () => {
    renderWithProviders(<AutopilotPanel />);
    expect(await mode(/apagado/i)).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("link", { name: "LG UltraGear 27GS60F" })).toBeInTheDocument();
    expect(screen.getByRole("row", { name: "Marca no admitida 90 40" })).toBeInTheDocument();
    expect(screen.getByText(/misma marca y tipo de producto cada 24 horas/)).toBeInTheDocument();
  });

  it("dice de dónde viene cada chollo que vuelve y cuándo se publicó", async () => {
    const item = base.queue[0];
    mocks.status.mockResolvedValue({
      ...base,
      queue: [
        item,
        {
          ...item,
          asin: "B0VUELVE01",
          origin: "returned",
          last_published_at: "2026-12-10T09:05:00Z",
        },
        { ...item, asin: "B0NOSALIO1", origin: "unsent" },
        // La web se despliega antes que la API: sin estos datos no se dice nada.
        { ...item, asin: "B0ANTIGUO1", origin: undefined, last_published_at: undefined },
      ],
    });
    renderWithProviders(<AutopilotPanel />);
    const rows = (await screen.findAllByRole("listitem")).map((row) => row.textContent);
    expect(rows[0]).not.toMatch(/publicación|programado/i);
    expect(rows[1]).toContain("Vuelve a bajar · Última publicación: 10/12/26, 10:05");
    expect(rows[2]).toContain("Programado que no salió · Última publicación: nunca");
    expect(rows[3]).toBe(rows[0]);
  });

  it("pasa a prueba sin preguntar", async () => {
    renderWithProviders(<AutopilotPanel />);
    await userEvent.click(await mode(/prueba/i));
    await waitFor(() => expect(mocks.setMode).toHaveBeenCalledWith("test", expect.anything()));
    expect(await mode(/prueba/i)).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByText("0 de 10")).toBeInTheDocument();
  });

  it("para ponerlo en marcha pide confirmación", async () => {
    renderWithProviders(<AutopilotPanel />);
    await userEvent.click(await mode(/en marcha/i));
    expect(mocks.setMode).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Cancelar" }));
    expect(mocks.setMode).not.toHaveBeenCalled();
    await userEvent.click(await mode(/en marcha/i));
    await userEvent.click(screen.getByRole("button", { name: "Poner en marcha" }));
    await waitFor(() => expect(mocks.setMode).toHaveBeenCalledWith("live", expect.anything()));
  });

  it("si falta configuración no deja encenderlo, pero sí apagarlo", async () => {
    mocks.status.mockResolvedValue({ ...base, mode: "live", missing: ["la clave de OpenAI"] });
    renderWithProviders(<AutopilotPanel />);
    expect(await screen.findByRole("alert")).toHaveTextContent("la clave de OpenAI");
    expect(await mode(/prueba/i)).toBeDisabled();
    expect(await mode(/apagado/i)).toBeEnabled();
  });

  it("si el cambio falla lo dice y no cambia el modo", async () => {
    mocks.setMode.mockRejectedValue(new ApiError(409, "Falta la clave de OpenAI", null));
    renderWithProviders(<AutopilotPanel />);
    await userEvent.click(await mode(/prueba/i));
    await waitFor(() => expect(mocks.error).toHaveBeenCalled());
    expect(await mode(/apagado/i)).toHaveAttribute("aria-pressed", "true");
  });

  it("guarda las marcas y permite volver a la lista inicial", async () => {
    renderWithProviders(<AutopilotPanel />);
    const box = await screen.findByRole("textbox", { name: "Marcas admitidas" });
    await userEvent.type(box, "\nSony*\n");
    await userEvent.click(screen.getByRole("button", { name: "GUARDAR MARCAS" }));
    await waitFor(() =>
      expect(mocks.setBrands).toHaveBeenCalledWith(["LG*", "Trust", "Sony*"], expect.anything()),
    );
    await userEvent.click(await screen.findByRole("button", { name: /lista inicial/i }));
    await waitFor(() => expect(mocks.setBrands).toHaveBeenLastCalledWith(null, expect.anything()));
  });

  it("un fallo del refresco avisa sin borrar las marcas a medio editar", async () => {
    const { queryClient } = renderWithProviders(<AutopilotPanel />);
    const box = await screen.findByRole("textbox", { name: "Marcas admitidas" });
    await userEvent.type(box, "\nSony");
    mocks.status.mockRejectedValue(new Error("x"));
    await act(() => queryClient.refetchQueries());

    expect(await screen.findByText(/no se ha podido actualizar/i)).toBeInTheDocument();
    expect(screen.queryByText(/error al cargar/i)).not.toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Marcas admitidas" })).toHaveValue(
      "LG*\nTrust\nSony",
    );
  });

  it("enseña las horas en la zona de España", async () => {
    // El entorno de pruebas puede estar en cualquier zona: a esa hora, en Madrid ya es día 24.
    mocks.status.mockResolvedValue({ ...base, last_published_at: "2026-12-23T23:30:00Z" });
    renderWithProviders(<AutopilotPanel />);
    expect(await screen.findByText("24/12/26, 0:30")).toBeInTheDocument();
  });

  it("error de carga", async () => {
    mocks.status.mockRejectedValue(new Error("x"));
    renderWithProviders(<AutopilotPanel />);
    expect(await screen.findByText(/error al cargar/i)).toBeInTheDocument();
  });
});
