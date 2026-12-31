/** Más allá de esto un precio deja de presentarse como actual (Amazon exige ≤ 24 h). */
const FRESH_HOURS = 24;

export const NO_OFFER_LABEL = "Actualmente no está en oferta";

const WITHOUT_STOCK = new Set(["unavailable", "not_found"]);
/** Con una API anterior a `availability`, el motivo del fin de oferta dice lo mismo. */
const ENDED_WITHOUT_STOCK = new Set(["out_of_stock", "not_found"]);

export interface NoOfferDeal {
  current_price: number;
  last_price_check_at?: string | null;
  /** `available`, `unavailable`, `not_found` o `unknown` en la última comprobación. */
  availability?: string | null;
  offer_end_reason?: string | null;
  store?: { name: string } | null;
}

/** Qué se puede decir del precio de una ficha sin oferta sin engañar a nadie. */
export type NoOfferPrice =
  /** Hay precio comprobado: se enseña con su fecha. */
  | { kind: "price"; checked: string }
  /** No había en la última comprobación: un precio que no se puede pagar no se enseña. */
  | { kind: "no_stock"; checked: string | null }
  /** Sin precio fiable (nunca comprobado, o de Amazon con más de 24 h). */
  | { kind: "ask" };

export function hoursSince(date: string, now: Date): number {
  return (now.getTime() - new Date(date).getTime()) / 3_600_000;
}

export function isFresh(hours: number): boolean {
  return hours <= FRESH_HOURS;
}

export function checkedAgo(hours: number): string {
  if (hours < 1) return "hace menos de 1 h";
  if (hours < 24) return `hace ${Math.floor(hours)} h`;
  const days = Math.floor(hours / 24);
  return `hace ${days} ${days === 1 ? "día" : "días"}`;
}

export function noOfferPrice(deal: NoOfferDeal, now: Date): NoOfferPrice {
  const hours = deal.last_price_check_at ? hoursSince(deal.last_price_check_at, now) : null;
  const withoutStock =
    deal.availability == null
      ? ENDED_WITHOUT_STOCK.has(deal.offer_end_reason ?? "")
      : WITHOUT_STOCK.has(deal.availability);
  if (withoutStock) {
    return { kind: "no_stock", checked: hours === null ? null : checkedAgo(hours) };
  }
  const isAmazon = (deal.store?.name ?? "").toLowerCase().startsWith("amazon");
  if (hours === null || !(deal.current_price > 0) || (isAmazon && !isFresh(hours))) {
    return { kind: "ask" };
  }
  const changed = isFresh(hours) ? "" : ": puede haber cambiado";
  return { kind: "price", checked: `${checkedAgo(hours)}${changed}` };
}
