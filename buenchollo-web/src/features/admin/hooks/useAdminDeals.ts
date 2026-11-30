/**
 * Listado admin de chollos + catálogos (tiendas/categorías).
 * Extraído de routes/admin.chollos.tsx (TD-03).
 *
 * Filtra por estado y por texto (título o marca) en el servidor y pagina con
 * «Cargar más»: antes solo traía los 200 más recientes y el resto no se veía.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { dealsService, type DealDetailData } from "@/services/api/deals";
import { errorMessage } from "@/lib/errors";
import { useAdminCatalogs } from "./useAdminCatalogs";

export const ADMIN_DEALS_PAGE_SIZE = 100;
const SEARCH_DEBOUNCE_MS = 300;

export function useAdminDeals() {
  const [deals, setDeals] = useState<DealDetailData[]>([]);
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [counts, setCounts] = useState<Record<string, number>>({});
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(false);
  const { stores, cats, subcats } = useAdminCatalogs();
  // Solo cuenta la última petición: un filtro cambiado a mitad no pisa al nuevo.
  const requestId = useRef(0);

  useEffect(() => {
    const timer = window.setTimeout(() => setQuery(search.trim()), SEARCH_DEBOUNCE_MS);
    return () => window.clearTimeout(timer);
  }, [search]);

  /** Recarga desde el principio el listado (las páginas ya vistas) y los recuentos. */
  const load = useCallback(
    (keep = 0) => {
      const id = ++requestId.current;
      const limit = Math.max(ADMIN_DEALS_PAGE_SIZE, keep);
      setLoading(true);
      Promise.all([
        dealsService.getAdminAll(statusFilter, limit, { q: query }),
        dealsService.getAdminCounts(query),
      ])
        .then(([items, byStatus]) => {
          if (id !== requestId.current) return;
          setDeals(items);
          setHasMore(items.length === limit);
          setCounts(byStatus);
        })
        .catch((err: unknown) => toast.error(errorMessage(err)))
        .finally(() => id === requestId.current && setLoading(false));
    },
    [statusFilter, query],
  );

  useEffect(() => {
    load();
  }, [load]);

  const loadMore = () => {
    const id = ++requestId.current;
    setLoading(true);
    dealsService
      .getAdminAll(statusFilter, ADMIN_DEALS_PAGE_SIZE, { q: query, offset: deals.length })
      .then((items) => {
        if (id !== requestId.current) return;
        setDeals((prev) => [...prev, ...items.filter((d) => !prev.some((p) => p.id === d.id))]);
        setHasMore(items.length === ADMIN_DEALS_PAGE_SIZE);
      })
      .catch((err: unknown) => toast.error(errorMessage(err)))
      .finally(() => id === requestId.current && setLoading(false));
  };

  /** Tras editar o borrar: misma vista, sin perder las páginas ya cargadas.
   *  Estable (lee el tamaño por ref) para no disparar efectos que dependan de ella. */
  const loaded = useRef(0);
  loaded.current = deals.length;
  const reload = useCallback(() => load(loaded.current), [load]);

  const remove = async (id: string) => {
    if (!confirm("¿Eliminar este chollo?")) return;
    try {
      await dealsService.delete(id);
      reload();
    } catch (e: unknown) {
      toast.error(errorMessage(e));
    }
  };

  return {
    deals,
    statusFilter,
    setStatusFilter,
    search,
    setSearch,
    counts,
    hasMore,
    loading,
    loadMore,
    stores,
    cats,
    subcats,
    load: reload,
    remove,
  };
}
