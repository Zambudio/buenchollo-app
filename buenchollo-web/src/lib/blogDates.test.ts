import { describe, expect, it } from "vitest";
import { editedAt, lastModifiedAt } from "./blogDates";

const published_at = "2026-12-18T20:00:01.498341Z";

describe("fecha de edición de un artículo", () => {
  it.each([
    ["las dos fechas iguales", published_at],
    // Artículos anteriores: al publicar se guardaba con unas décimas menos.
    ["décimas antes de publicarse", "2026-12-18T20:00:01.003379Z"],
    ["última edición en borrador", "2026-12-07T04:58:17Z"],
  ])("recién publicado (%s): sin edición y modificado al publicarse", (_, updated_at) => {
    expect(editedAt({ published_at, updated_at })).toBeNull();
    expect(lastModifiedAt({ published_at, updated_at })).toBe(published_at);
  });

  it("editado después de publicarse: la fecha de la edición", () => {
    const updated_at = "2026-12-23T09:06:51Z";
    expect(editedAt({ published_at, updated_at })).toBe(updated_at);
    expect(lastModifiedAt({ published_at, updated_at })).toBe(updated_at);
  });

  it("sin publicar o sin fechas no inventa una edición", () => {
    expect(editedAt({ published_at: null, updated_at: published_at })).toBeNull();
    expect(lastModifiedAt({ published_at: null, updated_at: published_at })).toBe(published_at);
    expect(lastModifiedAt({ published_at: null, updated_at: null })).toBeNull();
  });
});
