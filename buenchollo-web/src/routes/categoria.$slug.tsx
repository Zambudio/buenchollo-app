import { createFileRoute, Link, notFound } from "@tanstack/react-router";
import { Layout } from "@/components/layout/Layout";
import { DealPagination } from "@/features/deals/components/DealPagination";
import { DealResults } from "@/features/deals/components/DealResults";
import { CategoryHero } from "@/features/categories/CategoryHero";
import { DealTag, ShelfCard } from "@/features/categories/CategoryVisuals";
import { buildCategoryTree, catalogCount, findCategory, plural } from "@/features/categories/tree";
import { categoriesService } from "@/services/api/categories";
import { dealsService } from "@/services/api/deals";
import { pageHead } from "@/lib/seo/head";
import { categoryCrumbs, categoryIntro, categoryPageSeo } from "@/lib/seo/category";
import { withFallback } from "@/lib/fallback";

const PAGE_SIZE = 48;
const NO_FAVORITES = new Set<string>();

function parsePage(search: Record<string, unknown>): { page?: number } {
  const page = Number(search.page);
  return { page: Number.isSafeInteger(page) && page >= 2 ? page : undefined };
}

export const Route = createFileRoute("/categoria/$slug")({
  component: CategoryPage,
  validateSearch: parsePage,
  loaderDeps: ({ search }) => ({ page: search.page ?? 1 }),
  loader: async ({ params, deps }) => {
    // Sin fallback: si la API falla es un 5xx, no un 404 que desindexe la página.
    const tree = buildCategoryTree(await categoriesService.overview());
    const found = findCategory(tree, params.slug);
    if (!found) throw notFound();
    const { node, parent } = found;
    // Primero lo que está en oferta y detrás el resto del catálogo de la categoría.
    // El total ya viene en el árbol; `/deals` se guarda 30 s en Cloudflare y `/deals/page`, no.
    const totalPages = Math.max(1, Math.ceil(catalogCount(node) / PAGE_SIZE));
    const page = Math.min(deps.page, totalPages);
    const items = await withFallback(
      dealsService.search({
        ...(parent ? { subcategory_id: node.id } : { category_id: node.id }),
        sort: "recent",
        include_expired: true,
        limit: PAGE_SIZE,
        offset: (page - 1) * PAGE_SIZE,
      }),
      [],
      "Error cargando los chollos de la categoría",
    );
    return { node, parent, list: { items, page, total_pages: totalPages } };
  },
  head: ({ loaderData }) => {
    if (!loaderData) return {};
    const { node, parent, list } = loaderData;
    return pageHead(
      categoryPageSeo({
        slug: node.slug,
        name: node.name,
        parent,
        intro: node.intro,
        activeCount: node.active_count,
        catalogCount: catalogCount(node),
        page: list.page,
        maxDiscount: node.max_discount,
        image: node.photo,
        deals: list.items.filter((deal) => deal.status !== "expired"),
      }),
    );
  },
});

function CategoryPage() {
  const { node, parent, list } = Route.useLoaderData();
  const navigate = Route.useNavigate();
  const deals = list.items;
  const noOfferCount = catalogCount(node) - node.active_count;
  const intro = categoryIntro(node.name, node.intro, Boolean(parent));
  const crumbs = categoryCrumbs(node.name, node.slug, parent);
  const prices = deals
    .filter((deal) => deal.status !== "expired" && list.page === 1)
    .map((deal) => deal.current_price)
    .filter((price) => price > 0);
  const siblings = parent ? parent.children.filter((child) => child.id !== node.id) : [];
  const lowerName = node.name.toLocaleLowerCase("es");

  return (
    <Layout>
      <div className="cat-page cat-wrap">
        <CategoryHero
          node={node}
          parent={parent}
          intro={intro}
          crumbs={crumbs}
          minPrice={prices.length ? Math.min(...prices) : null}
        />

        {!parent && node.top_deals.length > 0 && (
          <section className="cat-section" aria-labelledby="lo-mejor">
            <h2 id="lo-mejor" className="cat-section-title">
              Lo mejor de {node.name} hoy
            </h2>
            <ul className="cat-tags is-wide">
              {node.top_deals.map((deal) => (
                <DealTag key={deal.slug} deal={deal} />
              ))}
            </ul>
          </section>
        )}

        {!parent && node.children.length > 0 && (
          <section className="cat-section" aria-labelledby="subcategorias">
            <h2 id="subcategorias" className="cat-section-title">
              Subcategorías de {node.name}
            </h2>
            <ul className="cat-shelf is-grid">
              {node.children.map((child) => (
                <ShelfCard key={child.id} node={child} />
              ))}
            </ul>
          </section>
        )}

        {parent && siblings.length > 0 && (
          <nav className="cat-section" aria-labelledby="mas-pasillos">
            <h2 id="mas-pasillos" className="cat-section-title is-small">
              Más pasillos de {parent.name}
            </h2>
            <ul className="cat-shelf is-rail">
              {siblings.map((child) => (
                <ShelfCard key={child.id} node={child} />
              ))}
            </ul>
          </nav>
        )}

        <section className="cat-section" aria-labelledby="todos">
          <h2 id="todos" className="cat-section-title">
            {noOfferCount > 0
              ? `Todos los productos de ${parent ? lowerName : node.name}`
              : node.active_count
                ? parent
                  ? `Los ${node.active_count} chollos de ${lowerName}`
                  : `Todos los chollos de ${node.name}`
                : "Sin chollos activos ahora"}
          </h2>
          {noOfferCount > 0 && (
            <p className="cat-muted">
              {node.active_count > 0
                ? `${plural(node.active_count, "chollo activo", "chollos activos")} y ${plural(noOfferCount, "producto que ahora no está", "productos que ahora no están")} en oferta, con su último precio comprobado.`
                : `Ahora ninguno está en oferta: te enseñamos su último precio comprobado.`}{" "}
              <Link to="/alertas/nueva" className="cat-link">
                Crea una alerta
              </Link>{" "}
              y te avisamos si baja.
            </p>
          )}
          {deals.length === 0 ? (
            <p className="cat-muted">
              Ahora no hay chollos de {lowerName}.{" "}
              <Link to="/alertas/nueva" className="cat-link">
                Crea una alerta
              </Link>{" "}
              y te avisamos cuando aparezca uno.
            </p>
          ) : (
            <DealResults deals={deals} favIds={NO_FAVORITES} loading={false} />
          )}
          <DealPagination
            currentPage={list.page}
            totalPages={list.total_pages}
            hrefForPage={(page) => `/categoria/${node.slug}${page === 1 ? "" : `?page=${page}`}`}
            onPageChange={(page) =>
              void navigate({ search: { page: page === 1 ? undefined : page }, hash: "todos" })
            }
          />
        </section>
      </div>
    </Layout>
  );
}
