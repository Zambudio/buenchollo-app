import { describe, expect, it } from "vitest";
import { z } from "zod";
import { textParam } from "@/lib/search-params";

const schema = z.object({ q: textParam });

describe("textParam", () => {
  it("devuelve texto aunque el router lo haya leído como número o booleano", () => {
    expect(schema.parse({ q: "sony" })).toEqual({ q: "sony" });
    expect(schema.parse({ q: 4070 })).toEqual({ q: "4070" });
    expect(schema.parse({ q: true })).toEqual({ q: "true" });
  });

  it("ignora lo que no es un valor suelto", () => {
    for (const q of [undefined, null, { a: 1 }, ["a"]]) {
      expect(schema.parse({ q }).q).toBeUndefined();
    }
  });
});
