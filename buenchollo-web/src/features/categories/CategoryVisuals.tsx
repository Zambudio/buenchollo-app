/**
 * Piezas visuales de las vistas de categorías (propuesta C · «Pasillos»): foto
 * de producto sobre peana blanca, abanico con los mejores chollos, pegatina de
 * descuento, etiquetas de chollo, tarjeta de subcategoría y migas de pan.
 */
import { Link } from "@tanstack/react-router";
import { formatPrice, hasRecommendedPrice } from "@/lib/format";
import { productImage } from "@/lib/product-image";
import type { Crumb } from "@/lib/seo/schema";
import type { OverviewDeal } from "@/services/api/categories";
import { catalogCount, fanImages, plural, type CategoryNode } from "./tree";

export function ProductPhoto({
  url,
  size,
  load = "lazy",
  className = "",
}: {
  url: string | null;
  /** Anchura en píxeles CSS a la que se pinta (cuadrada). */
  size: number;
  /** `high`: la imagen LCP; `eager`: visible al cargar; `lazy`: el resto. */
  load?: "high" | "eager" | "lazy";
  className?: string;
}) {
  const image = url ? productImage(url, size) : null;
  return (
    <span className={`cat-plinth ${className}`}>
      {image && (
        <img
          src={image.src}
          srcSet={image.srcSet}
          alt=""
          width={size}
          height={size}
          loading={load === "lazy" ? "lazy" : "eager"}
          fetchPriority={load === "high" ? "high" : undefined}
          decoding="async"
        />
      )}
    </span>
  );
}

export function Sticker({ max, size = "md" }: { max: number | null; size?: "sm" | "md" | "lg" }) {
  if (!max) return null;
  return (
    <span
      className={`cat-sticker is-${size}`}
      role="img"
      aria-label={`Hasta ${max} % de descuento`}
    >
      <small aria-hidden="true">hasta</small>
      <b aria-hidden="true">−{max}%</b>
    </span>
  );
}

export function Fan({
  node,
  size,
  priority = false,
}: {
  node: CategoryNode;
  size: number;
  priority?: boolean;
}) {
  const images = fanImages(node);
  return (
    <span className={`cat-fan n${images.length}`} aria-hidden="true">
      {images.map((url, index) => (
        <span key={`${url}-${index}`} className="cat-fan-card">
          <ProductPhoto
            url={url}
            size={size}
            load={priority ? (index === 0 ? "high" : "eager") : "lazy"}
          />
        </span>
      ))}
    </span>
  );
}

export function DealTag({ deal }: { deal: OverviewDeal }) {
  const hasOld = deal.previous_price != null && deal.previous_price > (deal.current_price ?? 0);
  return (
    <li>
      <Link to="/chollo/$slug" params={{ slug: deal.slug }} className="cat-tag">
        <ProductPhoto url={deal.image_url} size={52} />
        <span className="cat-tag-title">{deal.title}</span>
        <span className="cat-tag-price">
          <span className="cat-price">{formatPrice(deal.current_price)}</span>
          {hasOld && hasRecommendedPrice(deal) && <span className="rrp-label">PVP</span>}
          {hasOld && <del className="cat-was">{formatPrice(deal.previous_price)}</del>}
        </span>
        {deal.discount_percentage ? (
          <span className="deal-discount">-{deal.discount_percentage}%</span>
        ) : null}
      </Link>
    </li>
  );
}

export function ShelfCard({ node }: { node: CategoryNode }) {
  const products = catalogCount(node);
  return (
    <li>
      <Link
        to="/categoria/$slug"
        params={{ slug: node.slug }}
        className={`cat-shelf-card ${products ? "" : "is-empty"}`}
      >
        <ProductPhoto url={node.photo} size={150} />
        <Sticker max={node.max_discount} size="sm" />
        <span className="cat-shelf-name">{node.name}</span>
        <span className="cat-shelf-count">
          {node.active_count
            ? plural(node.active_count, "chollo", "chollos")
            : products
              ? plural(products, "producto", "productos")
              : "Sin chollos hoy"}
        </span>
        {node.top_deals.length > 0 && (
          <span className="cat-shelf-mini" aria-hidden="true">
            {node.top_deals.slice(0, 2).map((deal) => (
              <span key={deal.slug}>
                <ProductPhoto url={deal.image_url} size={22} />
                <span className="cat-price">{formatPrice(deal.current_price)}</span>
              </span>
            ))}
          </span>
        )}
      </Link>
    </li>
  );
}

export function Crumbs({ items }: { items: Crumb[] }) {
  return (
    <nav className="cat-crumbs" aria-label="Migas de pan">
      <ol>
        {items.map((item, index) =>
          index === items.length - 1 ? (
            <li key={item.path}>
              <span aria-current="page">{item.name}</span>
            </li>
          ) : (
            <li key={item.path}>
              <Link to={item.path}>{item.name}</Link>
            </li>
          ),
        )}
      </ol>
    </nav>
  );
}
