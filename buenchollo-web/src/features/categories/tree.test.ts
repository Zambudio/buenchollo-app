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
    row({ id: "altavoces", parent_id: "audio", name: "Altavoces", active_count: 2 }),
    row({
      id: "auriculares",
      parent_id: "audio",
      name: "Auriculares",
      cover_image_url: "auris.jpg",
      active_count: 3,
    }),
  ];
  const tree = buildCategoryTree(rows);

  it("ordena principales y subcategorías por chollos activos", () => {
    expect(tree.map((n) => n.slug)).toEqual(["audio", "redes"]);
    expect(tree[0]!.children.map((n) => n.slug)).toEqual(["auriculares", "altavoces"]);
  });

  it("más chollos primero, empate alfabético en español y las vacías al final", () => {
    const sorted = buildCategoryTree([
      row({ id: "energia", name: "Energía", active_count: 0, display_order: 1 }),
      row({ id: "audio", name: "Audio", active_count: 27, display_order: 9 }),
      row({ id: "gaming", name: "Gaming y Consolas", active_count: 13 }),
      row({ id: "electro", name: "Electrodomésticos", active_count: 7 }),
      row({ id: "domotica", name: "Domótica", active_count: 7 }),
      row({ id: "almacenamiento", name: "Almacenamiento", active_count: 0 }),
      row({ id: "sub-b", parent_id: "audio", name: "Barras", active_count: 1 }),
      row({ id: "sub-a", parent_id: "audio", name: "Ámbito", active_count: 1 }),
      row({ id: "sub-z", parent_id: "audio", name: "Zumbadores", active_count: 4 }),
      row({ id: "sub-0", parent_id: "audio", name: "Aaa", active_count: 0 }),
    ]);
    expect(sorted.map((n) => n.slug)).toEqual([
      "audio",
      "gaming",
      "domotica",
      "electro",
      "almacenamiento",
      "energia",
    ]);
    expect(sorted[0]!.children.map((n) => n.slug)).toEqual(["sub-z", "sub-a", "sub-b", "sub-0"]);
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
