/** Etiquetas y resumen de la revisión diaria de precios (catálogo permanente). */

export const TRANSITION_LABEL: Record<string, string> = {
  offer_ended: "Oferta terminada",
  reactivated: "Reactivada",
  returned_to_web: "Vuelve a la web sin avisos",
  price_dropped: "Bajada de precio",
  purged: "Eliminada",
  draft_activated: "Borrador publicado en oferta",
  draft_no_offer: "Borrador publicado sin oferta",
};

export const REASON_LABEL: Record<string, string> = {
  price_increase: "Subió de precio",
  no_longer_deal: "Ya no es oferta",
  out_of_stock: "Sin stock",
  low_discount: "No llegaba al 10 % de descuento",
  not_found: "Ya no está en la tienda",
  expired_date: "Caducada por fecha",
  manual: "Terminada a mano",
  deal_again: "Vuelve a estar en oferta",
  price_drop: "Ha bajado de precio",
  listing_purged: "Tienda retirada del producto",
  product_purged: "Producto sin tiendas",
};

export function describeChange(transition: string, reason: string): string {
  return `${TRANSITION_LABEL[transition] ?? transition} · ${REASON_LABEL[reason] ?? reason}`;
}

const SUMMARY: [string, string, string][] = [
  ["offer_ended", "oferta terminada", "ofertas terminadas"],
  ["reactivated", "reactivada", "reactivadas"],
  ["returned_to_web", "de vuelta en la web sin avisos", "de vuelta en la web sin avisos"],
  ["price_dropped", "bajada de precio", "bajadas de precio"],
  ["purged", "eliminada", "eliminadas"],
  ["draft_activated", "borrador en oferta", "borradores en oferta"],
  ["draft_no_offer", "borrador sin oferta", "borradores sin oferta"],
];

export function summarizeTransitions(items: { transition: string }[]): string {
  const parts = SUMMARY.flatMap(([key, one, many]) => {
    const count = items.filter((item) => item.transition === key).length;
    return count ? [`${count} ${count === 1 ? one : many}`] : [];
  });
  return parts.length ? parts.join(" · ") : "Sin cambios";
}
