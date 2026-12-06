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

describe("buildCategoryTree: orden con la forma real de /categories/overview", () => {
  // La API cuenta cada chollo en su categoría principal Y en su subcategoría, así que el
  // `active_count` del padre ya agrega los de sus subcategorías (más los que no tienen
  // subcategoría). La web ordena por ese total y no vuelve a sumar a los hijos.
  const overview = [
    // Audio: 1 chollo propio + 4 en Auriculares + 3 en Altavoces = 8.
    row({ id: "audio", name: "Audio", active_count: 8 }),
    row({ id: "auriculares", parent_id: "audio", name: "Auriculares", active_count: 4 }),
    row({ id: "altavoces", parent_id: "audio", name: "Altavoces", active_count: 3 }),
    // Redes: 6 chollos propios, sin subcategorías con chollos.
    row({ id: "redes", name: "Redes", active_count: 6 }),
    row({ id: "routers", parent_id: "redes", name: "Routers", active_count: 0 }),
    // Móviles: todo en subcategorías (0 propios), total 7.
    row({ id: "moviles", name: "Móviles", active_count: 7 }),
    row({ id: "fundas", parent_id: "moviles", name: "Fundas", active_count: 7 }),
    // Energía: sin chollos.
    row({ id: "energia", name: "Energía", active_count: 0 }),
  ];

  it("el padre se ordena por el total agregado de sus subcategorías", () => {
    expect(buildCategoryTree(overview).map((n) => n.slug)).toEqual([
      "audio",
      "moviles",
      "redes",
      "energia",
    ]);
  });

  it("no vuelve a sumar a los hijos: usa el active_count del padre tal cual", () => {
    const tree = buildCategoryTree([
      row({ id: "x", name: "X", active_count: 6 }),
      row({ id: "x1", parent_id: "x", name: "X1", active_count: 4 }),
      row({ id: "x2", parent_id: "x", name: "X2", active_count: 2 }),
      row({ id: "y", name: "Y", active_count: 7 }),
    ]);
    expect(tree.map((n) => [n.slug, n.active_count])).toEqual([
      ["y", 7],
      ["x", 6],
    ]);
    expect(totalActive(tree)).toBe(13);
  });
});

describe("buildCategoryTree: orden determinista", () => {
  const rows = [
    row({ id: "electro", name: "Electrodomésticos", active_count: 3 }),
    row({ id: "energia", name: "Energía", active_count: 3 }),
    row({ id: "ebooks", name: "Ebooks", active_count: 3 }),
    row({ id: "almac", name: "Almacenamiento", active_count: 0 }),
    row({ id: "ambito", name: "Ámbito", active_count: 0 }),
    row({ id: "audio", name: "Audio", active_count: 0 }),
    row({ id: "zeta", name: "Zeta", active_count: 9 }),
    row({ id: "s-eco", parent_id: "zeta", name: "Écija", active_count: 2 }),
    row({ id: "s-ea", parent_id: "zeta", name: "Eagle", active_count: 2 }),
    row({ id: "s-ez", parent_id: "zeta", name: "Ezcaray", active_count: 2 }),
    row({ id: "s-a", parent_id: "zeta", name: "Árbol", active_count: 5 }),
  ];
  const expected = {
    mains: ["zeta", "ebooks", "electro", "energia", "almac", "ambito", "audio"],
    subs: ["s-a", "s-ea", "s-eco", "s-ez"],
  };

  // Permutaciones fijas (reproducibles): inversa, rotaciones y entrelazado.
  const permutations = [
    rows,
    [...rows].reverse(),
    ...[1, 3, 5, 7].map((k) => [...rows.slice(k), ...rows.slice(0, k)]),
    [...rows.filter((_, i) => i % 2), ...rows.filter((_, i) => !(i % 2))],
  ];

  it.each(permutations.map((input, i) => [i, input] as const))(
    "permutación %i: mismo orden con empates y acentos (Á/É)",
    (_, input) => {
      const tree = buildCategoryTree(input);
      expect(tree.map((n) => n.slug)).toEqual(expected.mains);
      expect(tree[0]!.children.map((n) => n.slug)).toEqual(expected.subs);
    },
  );

  it("no muta la entrada", () => {
    const input = [...rows].reverse();
    const before = input.map((r) => r.id);
    buildCategoryTree(input);
    expect(input.map((r) => r.id)).toEqual(before);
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
