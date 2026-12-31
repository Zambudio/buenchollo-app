import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { NoOfferPriceBlock, PriceFreshness } from "./PriceStatus";

const NOW = new Date("2026-11-05T12:00:00Z");
const hoursAgo = (h: number) => new Date(NOW.getTime() - h * 3_600_000).toISOString();

describe("PriceFreshness", () => {
  const show = (lastPriceCheckAt: string | null) =>
    render(<PriceFreshness lastPriceCheckAt={lastPriceCheckAt} now={NOW} />).container;

  it("comprobado hoy: indica cuándo", () => {
    expect(show(hoursAgo(0.5))).toHaveTextContent("Precio comprobado hace menos de 1 h");
  });

  it("comprobación antigua: avisa de que puede haber cambiado", () => {
    expect(show(hoursAgo(50))).toHaveTextContent("Precio de hace 2 días: puede haber cambiado");
  });

  it("sin comprobación no pinta nada", () => {
    expect(show(null)).toBeEmptyDOMElement();
  });
});

describe("NoOfferPriceBlock", () => {
  const show = (deal: Partial<Parameters<typeof NoOfferPriceBlock>[0]["deal"]>) => {
    const { container } = render(
      <NoOfferPriceBlock
        now={NOW}
        deal={{
          current_price: 177.5,
          last_price_check_at: hoursAgo(5),
          availability: "available",
          store: { name: "Amazon" },
          ...deal,
        }}
      />,
    );
    expect(screen.getByText("Actualmente no está en oferta")).toBeInTheDocument();
    expect(container.innerHTML).not.toContain("alert-red");
    return container;
  };

  it("enseña el último precio y cuándo se comprobó", () => {
    const block = show({});
    expect(block).toHaveTextContent("177,50 €");
    expect(block).toHaveTextContent("Último precio en Amazon, comprobado hace 5 h");
  });

  it("un precio de Amazon de más de 24 h no se enseña", () => {
    const block = show({ last_price_check_at: hoursAgo(30) });
    expect(block).not.toHaveTextContent("€");
    expect(block).toHaveTextContent("Consulta el precio de hoy en Amazon.");
  });

  it("otra tienda con precio antiguo: avisa de que puede haber cambiado", () => {
    expect(
      show({ last_price_check_at: hoursAgo(72), store: { name: "Coolmod" } }),
    ).toHaveTextContent("comprobado hace 3 días: puede haber cambiado");
  });

  it("nunca comprobado o sin precio: invita a consultarlo", () => {
    expect(show({ last_price_check_at: null, store: null })).toHaveTextContent(
      "Consulta el precio de hoy en la tienda.",
    );
  });

  it.each([
    { availability: "unavailable" },
    { availability: "not_found" },
    { availability: undefined, offer_end_reason: "out_of_stock" },
  ])("sin stock: lo dice y no enseña precio (%o)", (deal) => {
    const block = show(deal);
    expect(block).not.toHaveTextContent("€");
    expect(block).toHaveTextContent("Sin stock en Amazon en la última comprobación (hace 5 h)");
  });

  it("con stock de nuevo enseña el precio aunque terminara por agotarse", () => {
    expect(show({ offer_end_reason: "out_of_stock" })).toHaveTextContent("177,50 €");
  });
});
