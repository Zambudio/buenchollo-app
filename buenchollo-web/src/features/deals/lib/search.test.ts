import { describe, expect, it } from "vitest";
import { includesNoOffer } from "./search";

describe("includesNoOffer", () => {
  it("regresión: buscar por título incluye las fichas «Sin oferta»", () => {
    expect(includesNoOffer({ q: "HUAWEI FreeClip 2 Auriculares Bluetooth" })).toBe(true);
  });

  it("sin texto o con descuento mínimo, solo ofertas vigentes", () => {
    expect(includesNoOffer({})).toBe(false);
    expect(includesNoOffer({ q: "   " })).toBe(false);
    expect(includesNoOffer({ q: "monitor", disc: 20 })).toBe(false);
  });
});
