import { createFileRoute, Link, notFound } from "@tanstack/react-router";
import { Layout } from "@/components/layout/Layout";
import { DealCard } from "@/features/deals/components/DealCard";
import { CategoryHero } from "@/features/categories/CategoryHero";
import { DealTag, ShelfCard } from "@/features/categories/CategoryVisuals";
import { buildCategoryTree, findCategory } from "@/features/categories/tree";
import { categoriesService } from "@/services/api/categories";
import { dealsService } from "@/services/api/deals";
import { pageHead } from "@/lib/seo/head";
import { categoryCrumbs, categoryIntro, categoryPageSeo } from "@/lib/seo/category";
import { withFallback } from "@/lib/fallback";

/** Chollos que se listan en la página; el resto, en /explorar con el filtro. */
const PAGE_DEALS = 48;

export const Route = createFileRoute("/categoria/$slug")({
  component: CategoryPage,
  loader: async ({ params }) => {
    // Sin fallback: si la API falla es un 5xx, no un 404 que desindexe la página.
    const tree = buildCategoryTree(await categoriesService.overview());
    const found = findCategory(tree, params.slug);
    if (!found) throw notFound();
    const { node, parent } = found;
    const deals = await withFallback(
      dealsService.search({
        ...(parent ? { subcategory_id: node.id } : { category_id: node.id }),
        limit: PAGE_DEALS,
      }),
      [],
      "Error cargando los chollos de la categoría",
    );
    return { node, parent, deals };
  },
  head: ({ loaderData }) => {
    if (!loaderData) return {};
    const { node, parent, deals } = loaderData;
    return pageHead(
      categoryPageSeo({
        slug: node.slug,
        name: node.name,
        parent,
        intro: node.intro,
        activeCount: node.active_count,
        maxDiscount: node.max_discount,
        image: node.photo,
        deals,
      }),
    );
  },
});

function CategoryPage() {
  const { node, parent, deals } = Route.useLoaderData();
  const intro = categoryIntro(node.name, node.intro, Boolean(parent));
  const crumbs = categoryCrumbs(node.name, node.slug, parent);
  const prices = deals.map((deal) => deal.current_price).filter((price) => price > 0);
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
            {node.active_count
              ? parent
                ? `Los ${node.active_count} chollos de ${lowerName}`
                : `Todos los chollos de ${node.name}`
              : "Sin chollos activos ahora"}
          </h2>
          {deals.length === 0 ? (
            <p className="cat-muted">
              Ahora no hay chollos de {lowerName}.{" "}
              <Link to="/alertas/nueva" className="cat-link">
                Crea una alerta
              </Link>{" "}
              y te avisamos cuando aparezca uno.
            </p>
          ) : (
            <div className="deal-feed-grid">
              {deals.map((deal) => (
                <DealCard key={deal.id} deal={deal} />
              ))}
            </div>
          )}
          {node.active_count > deals.length && (
            <Link
              to="/explorar"
              search={parent ? { cat: parent.slug, sub: node.slug } : { cat: node.slug }}
              className="cat-see"
            >
              Ver los {node.active_count} chollos en el buscador →
            </Link>
          )}
        </section>
      </div>
    </Layout>
  );
}
