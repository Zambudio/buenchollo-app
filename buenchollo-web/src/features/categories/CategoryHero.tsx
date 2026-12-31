/** Cabecera de una categoría o subcategoría: migas, H1 «Chollos de X», intro,
 *  datos clave y el escaparate en abanico con la pegatina de descuento. */
import { formatPrice } from "@/lib/format";
import type { Crumb } from "@/lib/seo/schema";
import { Crumbs, Fan, Sticker } from "./CategoryVisuals";
import { catalogCount, plural, type CategoryNode } from "./tree";

export function CategoryHero({
  node,
  parent,
  intro,
  crumbs,
  minPrice,
}: {
  node: CategoryNode;
  parent: CategoryNode | null;
  intro: string;
  crumbs: Crumb[];
  /** Precio más bajo entre los chollos listados. */
  minPrice: number | null;
}) {
  return (
    <header className="cat-hero">
      <div className="cat-hero-text">
        <Crumbs items={crumbs} />
        <p className="eyebrow">
          {parent
            ? `Pasillo de ${parent.name}`
            : plural(node.children.length, "subcategoría", "subcategorías")}
        </p>
        <h1>
          Chollos de <span>{node.name}</span>
        </h1>
        <p className="cat-lead">{intro}</p>
        <p className="cat-facts">
          <span>
            <b>{node.active_count}</b>{" "}
            {node.active_count === 1 ? "chollo activo" : "chollos activos"}
          </span>
          {catalogCount(node) > node.active_count && (
            <span>
              <b>{catalogCount(node)}</b> productos en total
            </span>
          )}
          {node.max_discount ? (
            <span>
              hasta <b>−{node.max_discount}%</b>
            </span>
          ) : null}
          {minPrice != null && (
            <span>
              desde <b className="cat-price">{formatPrice(minPrice)}</b>
            </span>
          )}
        </p>
      </div>
      <div className="cat-hero-visual">
        <Fan node={node} size={190} priority />
        <Sticker max={node.max_discount} size="lg" />
      </div>
    </header>
  );
}
