import { screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { DealResults } from "@/features/deals/components/DealResults";
import type { DealCardData } from "@/features/deals/components/DealCard";
import { renderWithProviders } from "@/test/utils";

vi.mock("@tanstack/react-router", () => ({
  Link: ({ children }: { children: React.ReactNode }) => <a href="#">{children}</a>,
}));
vi.mock("@/hooks/useAuth", () => ({ useAuth: () => ({ user: null }) }));

const card = (id: string, title: string, status: string): DealCardData => ({
  id,
  title,
  slug: id,
  image_url: null,
  current_price: 100,
  previous_price: 150,
  discount_percentage: 33,
  temperature: 0,
  published_at: "2026-12-01T10:00:00Z",
  status,
  store: { id: "s", name: "Amazon", slug: "amazon" },
});

describe("DealResults", () => {
  it("regresión: las fichas «Sin oferta» encontradas salen aparte, detrás de las ofertas", () => {
    renderWithProviders(
      <DealResults
        deals={[
          card("a", "Auriculares en oferta", "active"),
          card("b", "HUAWEI FreeClip 2 Auriculares Bluetooth", "expired"),
        ]}
        favIds={new Set()}
        loading={false}
      />,
    );
    const section = screen.getByRole("region", { name: /sin oferta ahora · 1 ficha/i });
    expect(
      within(section).getByText("HUAWEI FreeClip 2 Auriculares Bluetooth"),
    ).toBeInTheDocument();
    expect(within(section).queryByText("Auriculares en oferta")).not.toBeInTheDocument();
  });

  it("sin fichas sin oferta no pinta la sección", () => {
    renderWithProviders(
      <DealResults deals={[card("a", "X", "active")]} favIds={new Set()} loading={false} />,
    );
    expect(screen.queryByRole("region")).not.toBeInTheDocument();
  });
});
