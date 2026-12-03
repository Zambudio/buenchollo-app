import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { DealDetailData } from "@/services/api/deals";
import { formatShortDateTime, statusDetail } from "./deal-status";

const NOW = new Date("2026-12-03T10:00:00Z");
const deal = (overrides: Partial<DealDetailData>) =>
  ({ status: "active", ...overrides }) as DealDetailData;

describe("statusDetail (columna Estado del admin)", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.setSystemTime(NOW);
  });
  afterEach(() => vi.useRealTimers());

  it("regresión: sin oferta en una sola línea con motivo y antigüedad del precio", () => {
    expect(
      statusDetail(
        deal({
          status: "expired",
          offer_end_reason: "price_increase",
          last_price_check_at: "2026-12-03T05:00:00Z",
        }),
      ),
    ).toBe("Subió de precio · comprobado hace 5 h");
  });

  it("borrador aparcado por el sistema", () => {
    expect(statusDetail(deal({ status: "draft", parked_reason: "out_of_stock" }))).toBe(
      "Aparcado · Sin stock",
    );
  });

  it("sin detalle si no hay nada que contar", () => {
    expect(statusDetail(deal({ status: "draft" }))).toBeNull();
  });
});

describe("formatShortDateTime", () => {
  it("fecha y hora compactas en hora de Madrid", () => {
    expect(formatShortDateTime("2026-11-30T22:59:00Z")).toBe("30/11/26, 23:59");
  });
});
