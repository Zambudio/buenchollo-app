import { describe, expect, it } from "vitest";
import { changedFields, toPayload, type PostForm } from "./postChanges";

const doc = { type: "doc", content: [] };
const form: PostForm = {
  title: "Los mejores NAS",
  excerpt: "Extracto",
  cover_image_url: "https://cdn/vieja.webp",
  cover_image_alt: "vieja",
  category_id: "c1",
  tags: ["nas"],
  seo_title: "",
  seo_description: "",
  canonical_url: "",
  og_image_url: "articulo - portada-1.png",
  is_featured: false,
};
const saved = toPayload(form, doc);

describe("changedFields", () => {
  it("con un formulario abierto antes de cambiar la portada, no la devuelve a la anterior", () => {
    const changes = changedFields(saved, toPayload({ ...form, title: "Otro título" }, doc));
    expect(changes).toEqual({ title: "Otro título" });
  });

  it("sin cambios no envía nada, aunque los objetos sean otros", () => {
    expect(
      changedFields(saved, toPayload({ ...form, tags: ["nas"] }, structuredClone(doc))),
    ).toEqual({});
  });

  it("al cambiar una imagen dice cuáles había, para detectar el conflicto", () => {
    const changes = changedFields(
      saved,
      toPayload({ ...form, og_image_url: "", cover_image_alt: "nueva" }, doc),
    );
    expect(changes).toEqual({
      og_image_url: null,
      cover_image_alt: "nueva",
      seen_images: {
        cover_image_url: "https://cdn/vieja.webp",
        cover_image_alt: "vieja",
        og_image_url: "articulo - portada-1.png",
      },
    });
  });
});
