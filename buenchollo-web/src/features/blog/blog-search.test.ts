import { describe, expect, it } from "vitest";
import { Route } from "@/routes/blog";

const validate = Route.options.validateSearch as (s: Record<string, unknown>) => unknown;

describe("/blog validateSearch", () => {
  it("acepta una búsqueda numérica como texto", () => {
    expect(validate({ q: 4070, category: 2026, page: 2 })).toEqual({
      q: "4070",
      category: "2026",
      page: 2,
    });
  });

  it.each([0, -1, 1.5, "abc"])("ignora la página %s", (page) => {
    expect(validate({ q: "ssd", page })).toEqual({ q: "ssd", page: undefined });
  });
});
