/** Integration test del componente DealCard.
 *
 *  Estrategia: probamos lo que el USUARIO ve y hace, no detalles internos
 *  (estado del useState, ciclo del useEffect del carrusel, etc.). Para
 *  ello mockeamos sólo las fronteras del componente:
 *
 *  - @tanstack/react-router → Link como <a> plano (no levantamos router).
 *  - @/hooks/useAuth → controlamos si hay user logueado.
 *  - @/services/api/deals → favoritesApi.toggle stub.
 *  - sonner.toast → spyable.
 */
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { DealCard, type DealCardData } from "@/features/deals/components/DealCard";
import { renderWithProviders } from "@/test/utils";

// vi.hoisted: estos mocks se materializan ANTES que los vi.mock(), que a su
// vez son hoisteados por Vitest al top del módulo. Sin esto, los vi.mock()
// no pueden referenciar las variables (ReferenceError).
const mocks = vi.hoisted(() => ({
  useAuth: vi.fn(),
  toggle: vi.fn(),
  toast: { error: vi.fn(), success: vi.fn() },
}));

vi.mock("@tanstack/react-router", () => ({
  Link: ({
    children,
    to,
    params,
    onMouseEnter,
  }: {
    children: React.ReactNode;
    to: string;
    params?: Record<string, string>;
    onMouseEnter?: () => void;
  }) => {
    const href = params
      ? Object.entries(params).reduce((acc, [k, v]) => acc.replace(`$${k}`, v), to)
      : to;
    return (
      <a href={href} onMouseEnter={onMouseEnter}>
        {children}
      </a>
    );
  },
}));

vi.mock("@/hooks/useAuth", () => ({ useAuth: mocks.useAuth }));

vi.mock("@/services/api/deals", async (importActual) => {
  const actual = await importActual<typeof import("@/services/api/deals")>();
  return { ...actual, favoritesApi: { toggle: mocks.toggle } };
});

vi.mock("sonner", () => ({ toast: mocks.toast }));

beforeEach(() => {
  mocks.useAuth.mockReturnValue({ user: null, isAdmin: false });
  mocks.toggle.mockReset();
  mocks.toast.error.mockReset();
});

function buildDeal(overrides: Partial<DealCardData> = {}): DealCardData {
  return {
    id: "d-1",
    title: "Monitor 27 pulgadas 4K",
    slug: "monitor-27-pulgadas-4k",
    image_url: "https://example.test/img.png",
    images: null,
    current_price: 199.99,
    previous_price: 299.99,
    discount_percentage: null,
    temperature: 120,
    affiliate_url: "https://amazon.es/dp/example",
    published_at: "2026-05-30T11:00:00Z",
    store: { id: "s-1", name: "Amazon", slug: "amazon" },
    category: { name: "Monitores", slug: "monitores" },
    ...overrides,
  };
}

describe("DealCard", () => {
  it("muestra el título y el precio formateado", () => {
    renderWithProviders(<DealCard deal={buildDeal()} />);

    expect(screen.getByRole("heading", { name: /monitor 27 pulgadas 4k/i })).toBeInTheDocument();
    expect(screen.getByText(/199,99/)).toBeInTheDocument();
    expect(screen.getByText(/299,99/)).toBeInTheDocument(); // precio tachado
  });

  it("muestra el autor solo en chollos de la comunidad", () => {
    const { unmount } = renderWithProviders(<DealCard deal={buildDeal()} />);
    expect(screen.queryByText(/compartido por/i)).not.toBeInTheDocument();
    unmount();

    renderWithProviders(
      <DealCard
        deal={buildDeal({
          source: "community",
          author: { username: "pepe", display_name: "Pepe G", avatar_url: null },
        })}
      />,
    );
    expect(screen.getByText(/compartido por/i)).toBeInTheDocument();
    expect(screen.getByText("Pepe G")).toBeInTheDocument();
  });

  it("muestra el descuento calculado en negativo", () => {
    renderWithProviders(<DealCard deal={buildDeal()} />);
    // (199.99/299.99) → 33% de descuento
    expect(screen.getByText(/-33%/)).toBeInTheDocument();
  });

  it("sin oferta: aspecto normal, aviso discreto y último precio con su fecha", () => {
    const checked = new Date(Date.now() - 3 * 3_600_000).toISOString();
    const { container } = renderWithProviders(
      <DealCard deal={buildDeal({ status: "expired", last_price_check_at: checked })} />,
    );
    expect(screen.getByText("Actualmente no está en oferta")).toBeInTheDocument();
    expect(screen.getByText("199,99 €")).toBeInTheDocument();
    expect(screen.getByText("Último precio, hace 3 h")).toBeInTheDocument();
    expect(container.innerHTML).not.toMatch(/grayscale|opacity-70|alert-red/);
    // Ni precio «antes» tachado ni descuento: no es una oferta vigente.
    expect(screen.queryByText(/-33%/)).not.toBeInTheDocument();
    expect(screen.queryByText("299,99 €")).not.toBeInTheDocument();
    expect(screen.queryByText(/ir a la oferta/i)).not.toBeInTheDocument();
    const cta = screen.getByRole("link", { name: "Ver Monitor 27 pulgadas 4K en Amazon" });
    expect(cta).toHaveTextContent("Ver en Amazon");
    expect(cta).toHaveClass("btn-cta");
    expect(cta).toHaveAttribute("href", "https://amazon.es/dp/example");
  });

  it("sin oferta y sin stock: lo dice y no enseña precio ni «Disponible en»", () => {
    renderWithProviders(
      <DealCard
        deal={buildDeal({
          status: "expired",
          last_price_check_at: new Date().toISOString(),
          availability: "unavailable",
        })}
      />,
    );
    expect(screen.getByText("Sin stock en la última comprobación")).toBeInTheDocument();
    expect(screen.queryByText(/199,99/)).not.toBeInTheDocument();
    expect(screen.queryByText("Disponible en")).not.toBeInTheDocument();
  });

  it("solo descarga la primera foto hasta que se pasa el ratón", async () => {
    const images = ["https://example.test/1.png", "https://example.test/2.png"];
    renderWithProviders(<DealCard deal={buildDeal({ images })} />);
    expect(screen.getAllByRole("img")).toHaveLength(1);
    await userEvent.hover(screen.getByRole("img"));
    expect(screen.getAllByRole("img")).toHaveLength(2);
  });

  it("muestra 'SIN_IMAGEN' cuando no hay imagen ni galería", () => {
    renderWithProviders(<DealCard deal={buildDeal({ image_url: null, images: null })} />);
    expect(screen.getByText(/sin_imagen/i)).toBeInTheDocument();
  });

  it("el título enlaza a la ruta de detalle del chollo", () => {
    renderWithProviders(<DealCard deal={buildDeal()} />);
    const heading = screen.getByRole("heading", { name: /monitor 27 pulgadas 4k/i });
    expect(heading.querySelector("a")).toHaveAttribute("href", "/chollo/monitor-27-pulgadas-4k");
  });

  it("el botón 'ir a la oferta' enlaza a la URL de afiliado", () => {
    renderWithProviders(<DealCard deal={buildDeal()} />);
    const link = screen.getByRole("link", {
      name: /ver oferta de monitor 27 pulgadas 4k en amazon/i,
    });
    expect(link).toHaveAttribute("href", "https://amazon.es/dp/example");
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", expect.stringContaining("nofollow"));
    expect(link).toHaveAttribute("rel", expect.stringContaining("sponsored"));
  });

  it("reserva espacio y difiere la decodificación de la imagen", () => {
    renderWithProviders(<DealCard deal={buildDeal()} />);
    const image = screen.getByRole("img", { name: /monitor 27 pulgadas 4k/i });

    expect(image).toHaveAttribute("width", "300");
    expect(image).toHaveAttribute("height", "300");
    expect(image).toHaveAttribute("loading", "lazy");
    expect(image).toHaveAttribute("decoding", "async");
  });

  it("click en favorito sin usuario logueado muestra toast de error", async () => {
    const user = userEvent.setup();
    renderWithProviders(<DealCard deal={buildDeal()} />);

    await user.click(screen.getByRole("button", { name: /guardar/i }));

    expect(mocks.toast.error).toHaveBeenCalledWith("Inicia sesión para guardar favoritos");
    expect(mocks.toggle).not.toHaveBeenCalled();
  });

  it("click en favorito con usuario logueado llama a la API", async () => {
    mocks.useAuth.mockReturnValue({ user: { id: "u-1" }, isAdmin: false });
    mocks.toggle.mockResolvedValue({ is_favorited: true });
    const user = userEvent.setup();

    renderWithProviders(<DealCard deal={buildDeal()} />);
    await user.click(screen.getByRole("button", { name: /guardar/i }));

    expect(mocks.toggle).toHaveBeenCalledWith("d-1");
    expect(mocks.toast.error).not.toHaveBeenCalled();
  });

  it("no muestra temperatura, voto de producto ni contador de comentarios", () => {
    renderWithProviders(
      <DealCard deal={buildDeal({ product_id: "product-1", comment_count: 0, temperature: 0 })} />,
    );
    expect(screen.queryByLabelText(/temperatura/i)).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /votar este producto/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /ver comentarios/i })).not.toBeInTheDocument();
  });

  it("el CTA a la tienda dice 'Ir a la oferta'", () => {
    renderWithProviders(<DealCard deal={buildDeal()} />);
    expect(screen.getByRole("link", { name: /ver oferta de/i })).toHaveTextContent(
      "Ir a la oferta",
    );
  });
});
