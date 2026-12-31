import { DealCard, type DealCardData } from "@/features/deals/components/DealCard";

/** Resultados en una sola lista: las ofertas vigentes y, a continuación, los
 *  productos que ahora no están en oferta (cada tarjeta lo indica). */
export function DealResults({
  deals,
  favIds,
  loading,
}: {
  deals: DealCardData[];
  favIds: Set<string>;
  loading: boolean;
}) {
  const ordered = [
    ...deals.filter((d) => d.status !== "expired"),
    ...deals.filter((d) => d.status === "expired"),
  ];
  return (
    <div className={`deal-feed-grid transition-opacity ${loading ? "opacity-60" : ""}`}>
      {ordered.map((d) => (
        <DealCard key={d.id} deal={d} isFavorite={favIds.has(d.id)} />
      ))}
    </div>
  );
}
