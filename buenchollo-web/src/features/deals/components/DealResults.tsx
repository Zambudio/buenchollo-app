import { DealCard, type DealCardData } from "@/features/deals/components/DealCard";

/** Resultados: las ofertas vigentes y, detrás y separadas, las fichas «Sin
 *  oferta» que encuentra la búsqueda por texto (nunca mezcladas como ofertas). */
export function DealResults({
  deals,
  favIds,
  loading,
}: {
  deals: DealCardData[];
  favIds: Set<string>;
  loading: boolean;
}) {
  const active = deals.filter((d) => d.status !== "expired");
  const noOffer = deals.filter((d) => d.status === "expired");
  const grid = `deal-feed-grid transition-opacity ${loading ? "opacity-60" : ""}`;
  return (
    <>
      {active.length > 0 && (
        <div className={grid}>
          {active.map((d) => (
            <DealCard key={d.id} deal={d} isFavorite={favIds.has(d.id)} />
          ))}
        </div>
      )}
      {noOffer.length > 0 && (
        <section aria-labelledby="no-offer-heading" className={active.length ? "mt-10" : ""}>
          <h2 id="no-offer-heading" className="font-mono text-xs uppercase text-alert-red mb-1">
            Sin oferta ahora · {noOffer.length} {noOffer.length === 1 ? "ficha" : "fichas"}
          </h2>
          <p className="font-mono text-xs text-muted-foreground mb-4">
            Productos que ya publicamos y hoy no están en oferta. Mostramos su último precio
            comprobado; volverán a salir como chollo si bajan.
          </p>
          <div className={grid}>
            {noOffer.map((d) => (
              <DealCard key={d.id} deal={d} isFavorite={favIds.has(d.id)} />
            ))}
          </div>
        </section>
      )}
    </>
  );
}
