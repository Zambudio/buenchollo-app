import { describe, expect, it } from "vitest";
import type { CategoryOverview } from "@/services/api/categories";
import { buildCategoryTree, fanImages, findCategory, totalActive } from "./tree";

function row(overrides: Partial<CategoryOverview> & { id: string }): CategoryOverview {
  return {
    name: overrides.id,
    slug: overrides.id,
    parent_id: null,
    display_order: 0,
    intro: null,
    cover_image_url: null,
    active_count: 0,
    max_discount: null,
    top_deals: [],
    ...overrides,
  };
}

const deal = (slug: string, image_url: string | null) => ({
  title: slug,
  slug,
  image_url,
  current_price: 10,
  previous_price: 20,
  discount_percentage: 50,
  store_name: "Amazon",
});

describe("buildCategoryTree", () => {
  const rows = [
    row({ id: "redes", display_order: 2, cover_image_url: "redes.jpg", active_count: 1 }),
    row({ id: "audio", display_order: 1, active_count: 5 }),
    row({ id: "altavoces", parent_id: "audio", name: "Altavoces" }),
    row({
      id: "auriculares",
      parent_id: "audio",
      name: "Auriculares",
      cover_image_url: "auris.jpg",
    }),
  ];
  const tree = buildCategoryTree(rows);

  it("ordena principales y subcategorías", () => {
    expect(tree.map((n) => n.slug)).toEqual(["audio", "redes"]);
    expect(tree[0]!.children.map((n) => n.slug)).toEqual(["altavoces", "auriculares"]);
  });

  it("ninguna sin foto: principal toma la de una subcategoría y la sub la del padre", () => {
    expect(tree[0]!.photo).toBe("auris.jpg");
    expect(tree[0]!.children[0]!.photo).toBe("auris.jpg");
    expect(tree[0]!.children[1]!.photo).toBe("auris.jpg");
    expect(tree[1]!.photo).toBe("redes.jpg");
  });

  it("busca por slug con su padre", () => {
    expect(findCategory(tree, "altavoces")?.parent?.slug).toBe("audio");
    expect(findCategory(tree, "redes")?.parent).toBeNull();
    expect(findCategory(tree, "nada")).toBeNull();
  });

  it("suma solo las principales", () => {
    expect(totalActive(tree)).toBe(6);
  });
});

describe("fanImages", () => {
  it("hasta 3 fotos de sus mejores chollos y, si no hay, la portada", () => {
    const [node] = buildCategoryTree([
      row({
        id: "a",
        cover_image_url: "c.jpg",
        top_deals: [
          deal("1", "1.jpg"),
          deal("2", null),
          deal("3", "3.jpg"),
          deal("4", "4.jpg"),
          deal("5", "5.jpg"),
        ],
      }),
    ]);
    expect(fanImages(node!)).toEqual(["1.jpg", "3.jpg", "4.jpg"]);
    const [empty] = buildCategoryTree([row({ id: "b", cover_image_url: "c.jpg" })]);
    expect(fanImages(empty!)).toEqual(["c.jpg"]);
  });

  it("la portada manual va delante aunque haya chollos activos", () => {
    const [node] = buildCategoryTree([
      row({
        id: "a",
        cover_image_url: "mia.webp",
        cover_is_manual: true,
        top_deals: [deal("1", "1.jpg"), deal("2", "2.jpg"), deal("3", "3.jpg")],
      }),
    ]);
    expect(node!.photo).toBe("mia.webp");
    expect(fanImages(node!)).toEqual(["mia.webp", "1.jpg", "2.jpg"]);
  });
});
