import { render } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { DealCardView, type DealCardData } from "./DealCardView";
import { formatPrice } from "@/lib/format";

vi.mock("@tanstack/react-router", () => ({
  Link: ({ children, to }: { children: React.ReactNode; to: string }) => (
    <a href={to}>{children}</a>
  ),
}));

const deal: DealCardData = {
  id: "d1",
  title: "Gratis",
  slug: "gratis",
  image_url: null,
  current_price: 0,
  previous_price: null,
  discount_percentage: null,
  temperature: 0,
  published_at: "2026-11-01T00:00:00Z",
};

describe("DealCardView precio", () => {
  it("la tarjeta interactiva siempre usa formatPrice (también con 0)", () => {
    const { container } = render(<DealCardView deal={deal} />);
    expect(container.querySelector(".price-now")!.textContent).toBe(formatPrice(0));
  });

  it("la vista previa sin precio muestra el marcador", () => {
    const { container } = render(<DealCardView preview deal={deal} />);
    expect(container.querySelector(".price-now")).toHaveTextContent("— €");
  });

  it("rotula el PVP recomendado solo cuando el chollo lo dice", () => {
    const priced = { ...deal, current_price: 75, previous_price: 100, discount_percentage: 25 };
    const old = (extra: Partial<DealCardData>) =>
      render(<DealCardView deal={{ ...priced, ...extra }} />).container.querySelector(".price-old")!
        .innerHTML;
    expect(old({ price_reference_type: "amazon_list_price" })).toContain("PVP recomendado");
    const plain = `<del>${formatPrice(100).replace(/\u00a0/g, "&nbsp;")}</del>`;
    for (const type of [undefined, null, "rrp", "manual_verified", "amazon_was_price"]) {
      expect(old({ price_reference_type: type })).toBe(plain);
    }
  });
});
