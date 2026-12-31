import { screen } from "@testing-library/react";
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
  it("una sola lista: primero lo que está en oferta y detrás el resto", () => {
    renderWithProviders(
      <DealResults
        deals={[
          card("b", "HUAWEI FreeClip 2", "expired"),
          card("a", "Auriculares en oferta", "active"),
        ]}
        favIds={new Set()}
        loading={false}
      />,
    );
    expect(screen.getAllByRole("heading").map((h) => h.textContent)).toEqual([
      "Auriculares en oferta",
      "HUAWEI FreeClip 2",
    ]);
    expect(screen.queryByRole("region")).not.toBeInTheDocument();
  });
});
