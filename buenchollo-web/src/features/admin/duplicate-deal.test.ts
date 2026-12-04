import { describe, expect, it } from "vitest";

import { duplicateMessage, publishedAgo, scheduledFor } from "./duplicate-deal";

const NOW = new Date("2026-12-04T12:00:00Z");
const base = { id: "d1", slug: "tv", title: "TV 55" };

describe("publishedAgo", () => {
  it("cuenta los días desde la última publicación", () => {
    expect(publishedAgo("2026-12-04T08:00:00Z", NOW)).toBe("publicado hoy");
    expect(publishedAgo("2026-12-03T08:00:00Z", NOW)).toBe("publicado hace 1 día");
    expect(publishedAgo("2026-11-24T12:00:00Z", NOW)).toBe("publicado hace 10 días");
  });

  it("sin fecha válida no inventa días", () => {
    expect(publishedAgo(null, NOW)).toBe("publicado");
    expect(publishedAgo("no-es-fecha", NOW)).toBe("publicado");
  });
});

describe("scheduledFor", () => {
  it("muestra día y hora en hora de España", () => {
    expect(scheduledFor("2026-12-06T17:00:00Z")).toBe("domingo, 6 de diciembre a las 18:00");
  });
});

describe("duplicateMessage", () => {
  it("programado: fecha y hora, sin permitir otra programación", () => {
    const text = duplicateMessage(
      { ...base, state: "scheduled", scheduled_at: "2026-12-06T17:00:00Z" },
      NOW,
    );
    expect(text).toContain("programado para el domingo, 6 de diciembre a las 18:00");
    expect(text).toContain("No se puede programar otra vez");
  });

  it("publicado: hace cuántos días", () => {
    const text = duplicateMessage(
      { ...base, state: "published", published_at: "2026-11-30T12:00:00Z" },
      NOW,
    );
    expect(text).toContain("publicado hace 4 días");
  });

  it("sin estado (guardado manual): mensaje clásico", () => {
    expect(duplicateMessage(base, NOW)).toContain("Ya existe el chollo «TV 55»");
  });
});
