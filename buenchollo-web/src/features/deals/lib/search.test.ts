import { describe, expect, it } from "vitest";
import { includesNoOffer } from "./search";

describe("includesNoOffer", () => {
  it("todos los listados incluyen las fichas sin oferta", () => {
    expect(includesNoOffer({})).toBe(true);
  });

  it("con descuento mínimo, solo ofertas vigentes", () => {
    expect(includesNoOffer({ disc: 20 })).toBe(false);
  });
});
