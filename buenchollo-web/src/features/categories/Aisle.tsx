/** Un «pasillo» del índice de categorías: escaparate con sus mejores chollos,
 *  datos clave y la estantería con todas sus subcategorías. */
import { Link } from "@tanstack/react-router";
import { DealTag, Fan, ShelfCard, Sticker } from "./CategoryVisuals";
import { catalogCount, plural, type CategoryNode } from "./tree";

export function Aisle({
  node,
  flip,
  priority,
}: {
  node: CategoryNode;
  flip: boolean;
  priority: boolean;
}) {
  const headingId = `pasillo-${node.slug}`;
  const products = catalogCount(node);
  return (
    <section
      id={node.slug}
      className={`cat-aisle ${flip ? "is-flip" : ""}`}
      aria-labelledby={headingId}
    >
      <Link
        to="/categoria/$slug"
        params={{ slug: node.slug }}
        className="cat-poster"
        tabIndex={-1}
        aria-hidden="true"
      >
        <Fan node={node} size={150} priority={priority} />
        <Sticker max={node.max_discount} />
      </Link>
      <div className="cat-aisle-body">
        <h2 id={headingId}>
          <Link to="/categoria/$slug" params={{ slug: node.slug }}>
            {node.name}
          </Link>
        </h2>
        <p className="cat-aisle-meta">
          <b>{node.active_count}</b> {node.active_count === 1 ? "chollo activo" : "chollos activos"}
          {node.children.length > 0 &&
            ` · ${plural(node.children.length, "subcategoría", "subcategorías")}`}
        </p>
        {node.top_deals.length > 0 ? (
          <ul className="cat-tags" aria-label={`Mejores chollos de ${node.name}`}>
            {node.top_deals.map((deal) => (
              <DealTag key={deal.slug} deal={deal} />
            ))}
          </ul>
        ) : (
          <p className="cat-muted">
            Ahora no hay chollos aquí.{" "}
            <Link to="/alertas/nueva" className="cat-link">
              Crea una alerta
            </Link>{" "}
            y te avisamos.
          </p>
        )}
        <Link to="/categoria/$slug" params={{ slug: node.slug }} className="cat-see">
          {products > node.active_count
            ? `Ver los ${products} productos de ${node.name}`
            : node.active_count > 1
              ? `Ver los ${node.active_count} chollos de ${node.name}`
              : node.active_count === 1
                ? `Ver el chollo de ${node.name}`
                : `Ver la categoría ${node.name}`}{" "}
          →
        </Link>
      </div>
      {node.children.length > 0 && (
        <ul className="cat-shelf" aria-label={`Subcategorías de ${node.name}`}>
          {node.children.map((child) => (
            <ShelfCard key={child.id} node={child} />
          ))}
        </ul>
      )}
    </section>
  );
}
