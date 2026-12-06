import { createFileRoute, Link } from "@tanstack/react-router";
import { Layout } from "@/components/layout/Layout";
import { Aisle } from "@/features/categories/Aisle";
import { Crumbs, ProductPhoto } from "@/features/categories/CategoryVisuals";
import { buildCategoryTree, totalActive } from "@/features/categories/tree";
import { withFallback } from "@/lib/fallback";
import { pageHead } from "@/lib/seo/head";
import { categoriesIndexSeo } from "@/lib/seo/category";
import { categoriesService } from "@/services/api/categories";

export const Route = createFileRoute("/categorias")({
  component: CategoriesPage,
  // Una sola llamada agregada: contadores, mayor descuento, vitrina y portada.
  loader: async () => ({
    tree: buildCategoryTree(
      await withFallback(categoriesService.overview(), [], "Error cargando las categorías"),
    ),
  }),
  head: ({ loaderData }) => {
    const tree = loaderData?.tree ?? [];
    return pageHead(categoriesIndexSeo(tree, totalActive(tree)));
  },
});

function CategoriesPage() {
  const { tree } = Route.useLoaderData();
  const total = totalActive(tree);
  return (
    <Layout>
      <div className="cat-page">
        <div className="cat-wrap cat-index-hero">
          <Crumbs
            items={[
              { name: "Inicio", path: "/" },
              { name: "Categorías", path: "/categorias" },
            ]}
          />
          <h1>Categorías</h1>
          <p className="cat-lead">
            Recorre la tienda por pasillos: en cada uno ves sus mejores chollos de hoy, el mayor
            descuento y todas sus subcategorías.
            {total > 0 && (
              <>
                {" "}
                Ahora hay <b>{total} chollos activos</b>.
              </>
            )}
          </p>
        </div>
        <nav className="cat-jump" aria-label="Ir a una categoría">
          <ul className="cat-wrap">
            {tree.map((node) => (
              <li key={node.id}>
                <a href={`#${node.slug}`}>
                  <ProductPhoto url={node.photo} size={28} />
                  <span>{node.name}</span>
                  <em>{node.active_count}</em>
                </a>
              </li>
            ))}
          </ul>
        </nav>
        <div className="cat-wrap cat-aisles">
          {tree.map((node, index) => (
            <Aisle key={node.id} node={node} flip={index % 2 === 1} priority={index === 0} />
          ))}
          {tree.length === 0 && (
            <p className="cat-muted">
              No hemos podido cargar las categorías. <Link to="/explorar">Explora los chollos</Link>
              .
            </p>
          )}
        </div>
      </div>
    </Layout>
  );
}
