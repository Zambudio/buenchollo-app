/**
 * SEO de las vistas de categorías: el índice (`/categorias`) y cada categoría o
 * subcategoría (`/categoria/$slug`), las que deben posicionar búsquedas como
 * «chollos de auriculares» u «ofertas de portátiles».
 *
 * La intro de cada página es la de la API (editable en el panel; la migración
 * `20261206120000` dio una propia a todas). Solo una categoría sin ningún
 * producto (ni en oferta ni sin ella) queda fuera del índice: sería una página vacía.
 */
import { withBrand, type PageSeo } from "./head";
import {
  breadcrumbSchema,
  collectionPageSchema,
  dealListSchema,
  linkListSchema,
  type Crumb,
  type ListedDeal,
} from "./schema";
import { clampDescription } from "./text";

export function categoryIntro(name: string, intro?: string | null, isSub = false): string {
  return (
    intro?.trim() ||
    `Chollos y ofertas de ${name}${isSub ? "" : " de tecnología"} seleccionados y verificados a diario. Comprobamos el precio y el stock para que solo veas descuentos reales.`
  );
}

const offers = (count: number) => `${count} ${count === 1 ? "oferta" : "ofertas"}`;

export function categoryCrumbs(
  name: string,
  slug: string,
  parent?: { slug: string; name: string } | null,
): Crumb[] {
  return [
    { name: "Inicio", path: "/" },
    { name: "Categorías", path: "/categorias" },
    ...(parent ? [{ name: parent.name, path: `/categoria/${parent.slug}` }] : []),
    { name, path: `/categoria/${slug}` },
  ];
}

export interface CategorySeoInput {
  slug: string;
  name: string;
  parent?: { slug: string; name: string } | null;
  intro?: string | null;
  activeCount: number;
  /** Activos más fichas sin oferta. */
  catalogCount: number;
  /** Página del listado; a partir de la 2 lleva canonical y título propios. */
  page?: number;
  maxDiscount?: number | null;
  image?: string | null;
  /** Chollos activos que lista la página, para el ItemList. */
  deals: ListedDeal[];
}

export function categoryPageSeo(input: CategorySeoInput): PageSeo {
  const { slug, name, parent, activeCount: count, maxDiscount, deals, page = 1 } = input;
  const path = `/categoria/${slug}${page > 1 ? `?page=${page}` : ""}`;
  const intro = categoryIntro(name, input.intro, Boolean(parent));
  const description = clampDescription(
    count > 0
      ? `${offers(count)} de ${name} activas hoy${maxDiscount ? `, hasta −${maxDiscount} %` : ""}. ${intro}`
      : `Ofertas de ${name}: ${intro}`,
  );
  const listName = `Chollos de ${name}`;
  return {
    title: withBrand(
      `${count > 0 ? `${listName}: ${offers(count)} hoy` : `${listName}: ofertas y descuentos`}${page > 1 ? ` · página ${page}` : ""}`,
    ),
    description,
    path,
    image: input.image,
    imageAlt: listName,
    noindex: input.catalogCount === 0,
    jsonLd: [
      collectionPageSchema(
        listName,
        path,
        description,
        deals.length > 0 ? dealListSchema(listName, deals) : undefined,
      ),
      breadcrumbSchema(categoryCrumbs(name, slug, parent)),
    ],
  };
}

export interface CategoryIndexItem {
  name: string;
  slug: string;
}

export function categoriesIndexSeo(categories: CategoryIndexItem[], activeCount: number): PageSeo {
  const path = "/categorias";
  const name = "Categorías de chollos de tecnología";
  const description = clampDescription(
    `${activeCount > 0 ? `${offers(activeCount)} activas hoy en ` : ""}${categories.length} categorías: ${categories
      .slice(0, 6)
      .map((category) => category.name.toLowerCase())
      .join(", ")} y más, con sus subcategorías.`,
  );
  return {
    title: withBrand(activeCount > 0 ? `${name}: ${offers(activeCount)} hoy` : name),
    description,
    path,
    jsonLd: [
      collectionPageSchema(
        name,
        path,
        description,
        linkListSchema(
          name,
          categories.map((category) => ({
            name: category.name,
            path: `/categoria/${category.slug}`,
          })),
        ),
      ),
      breadcrumbSchema([
        { name: "Inicio", path: "/" },
        { name: "Categorías", path },
      ]),
    ],
  };
}
