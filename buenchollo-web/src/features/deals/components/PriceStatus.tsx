import { formatPrice } from "@/lib/format";
import {
  checkedAgo,
  hoursSince,
  isFresh,
  NO_OFFER_LABEL,
  noOfferPrice,
  type NoOfferDeal,
} from "@/features/deals/lib/no-offer";

/** De cuándo es el precio de una oferta vigente. */
export function PriceFreshness({
  lastPriceCheckAt,
  now = new Date(),
}: {
  lastPriceCheckAt: string | null | undefined;
  /** Inyectable para tests; por defecto, el momento del render. */
  now?: Date;
}) {
  if (!lastPriceCheckAt) return null;
  const hours = hoursSince(lastPriceCheckAt, now);
  return (
    <p className="product-price-freshness mb-3 font-mono text-xs text-muted-foreground">
      {isFresh(hours)
        ? `Precio comprobado ${checkedAgo(hours)}`
        : `Precio de ${checkedAgo(hours)}: puede haber cambiado`}
    </p>
  );
}

/**
 * Precio de una ficha sin oferta: el último comprobado por la revisión diaria y
 * su fecha, sin precio tachado ni descuento. Si no había stock o el precio ya no
 * es fiable, lo dice en vez de enseñar una cifra.
 */
export function NoOfferPriceBlock({ deal, now = new Date() }: { deal: NoOfferDeal; now?: Date }) {
  const price = noOfferPrice(deal, now);
  const store = deal.store?.name || "la tienda";
  return (
    <div className="product-price-current mb-3">
      <span className="no-offer-chip">{NO_OFFER_LABEL}</span>
      {price.kind === "price" && (
        <>
          <span className="product-price mt-3 block font-mono tabular-nums leading-none">
            {formatPrice(deal.current_price)}
          </span>
          <p className="mt-2 font-mono text-xs text-muted-foreground">
            Último precio en {store}, comprobado {price.checked}
          </p>
        </>
      )}
      {price.kind === "no_stock" && (
        <p className="mt-2 text-sm text-foreground">
          Sin stock en {store} en la última comprobación{price.checked && ` (${price.checked})`}.
          Puede haber vuelto: míralo en la tienda.
        </p>
      )}
      {price.kind === "ask" && (
        <p className="mt-2 text-sm text-foreground">Consulta el precio de hoy en {store}.</p>
      )}
    </div>
  );
}
