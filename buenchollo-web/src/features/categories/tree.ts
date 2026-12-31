/**
 * Árbol de categorías a partir de `GET /categories/overview` (funciones puras).
 *
 * Cada nodo lleva su foto resuelta para que ninguna categoría se pinte sin
 * imagen: la suya; si no tiene, la de su categoría padre (subcategorías) o la
 * de su primera subcategoría con foto (principales).
 */
import type { CategoryOverview } from "@/services/api/categories";

export interface CategoryNode extends CategoryOverview {
  photo: string | null;
  children: CategoryNode[];
}

/** Más chollos activos primero; a igualdad, alfabético (las que no tienen quedan al final). */
const byActiveDeals = (a: CategoryOverview, b: CategoryOverview) =>
  b.active_count - a.active_count || a.name.localeCompare(b.name, "es");

export function buildCategoryTree(rows: CategoryOverview[]): CategoryNode[] {
  const mains = rows.filter((row) => !row.parent_id).sort(byActiveDeals);
  return mains.map((main) => {
    const subs = rows.filter((row) => row.parent_id === main.id).sort(byActiveDeals);
    const photo =
      main.cover_image_url ?? subs.find((sub) => sub.cover_image_url)?.cover_image_url ?? null;
    return {
      ...main,
      photo,
      children: subs.map((sub) => ({ ...sub, photo: sub.cover_image_url ?? photo, children: [] })),
    };
  });
}

export interface CategoryLookup {
  node: CategoryNode;
  parent: CategoryNode | null;
}

export function findCategory(tree: CategoryNode[], slug: string): CategoryLookup | null {
  for (const main of tree) {
    if (main.slug === slug) return { node: main, parent: null };
    const sub = main.children.find((child) => child.slug === slug);
    if (sub) return { node: sub, parent: main };
  }
  return null;
}

/** Fotos del abanico: las de sus mejores chollos (hasta 3) o, sin chollos, su
 *  portada. Una portada manual va siempre delante (es la carta de encima). */
export function fanImages(node: CategoryNode): string[] {
  const deals = node.top_deals
    .map((deal) => deal.image_url)
    .filter((url): url is string => Boolean(url));
  if (node.cover_is_manual && node.photo) {
    return [node.photo, ...deals.filter((url) => url !== node.photo)].slice(0, 3);
  }
  if (deals.length) return deals.slice(0, 3);
  return node.photo ? [node.photo] : [];
}

/** Productos que se ven al entrar: chollos activos y fichas sin oferta. */
export function catalogCount(node: CategoryOverview): number {
  return node.catalog_count ?? node.active_count;
}

/** Cada chollo cuenta en una sola categoría principal: la suma no repite. */
export function totalActive(tree: CategoryNode[]): number {
  return tree.reduce((sum, main) => sum + main.active_count, 0);
}

export function plural(count: number, one: string, many: string): string {
  return `${count} ${count === 1 ? one : many}`;
}
