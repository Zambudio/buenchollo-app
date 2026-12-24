import { logError } from "@/lib/logger";
import { createFileRoute } from "@tanstack/react-router";
import { useEffect, useRef, useState } from "react";
import { Layout } from "@/components/layout/Layout";
import { type DealCardData } from "@/features/deals/components/DealCard";
import { DealResults } from "@/features/deals/components/DealResults";
import { includesNoOffer } from "@/features/deals/lib/search";
import { DealPagination } from "@/features/deals/components/DealPagination";
import { StoreSearch } from "@/features/store-search/StoreSearch";
import { NumberFilter } from "@/features/deals/components/NumberFilter";
import { useAuth } from "@/hooks/useAuth";
import { textParam } from "@/lib/search-params";
import { SITE_URL } from "@/lib/site";
import { z } from "zod";
import { dealsService, favoritesApi } from "@/services/api/deals";
import { categoriesService, type Category } from "@/services/api/categories";
import { ApiError } from "@/services/api/client";
import { storesService, type Store } from "@/services/api/stores";

const search = z.object({
  q: textParam,
  cat: textParam,
  sub: textParam,
  store: textParam,
  min: z.number().min(0).optional().catch(undefined),
  max: z.number().min(0).optional().catch(undefined),
  disc: z.number().min(0).max(99).optional().catch(undefined),
  sort: z.enum(["recent", "popular", "discount", "price_asc"]).optional().catch(undefined),
  page: z.number().int().min(1).optional().catch(undefined),
});

/** Shape de los search params de /explorar. Compartido para que otros
 *  componentes (Header, CategoriesDrawer) puedan tipar sus enlaces. */
export type ExplorarSearch = z.infer<typeof search>;

/** «popular» ordenaba por votos (todos a 0): ya no se ofrece, pero las URLs
 *  antiguas con `?sort=popular` siguen funcionando como «más recientes». */
function sortOf(sort: ExplorarSearch["sort"]): "recent" | "discount" | "price_asc" {
  return !sort || sort === "popular" ? "recent" : sort;
}

const PAGE_SIZE = 30;

export const Route = createFileRoute("/explorar")({
  component: ExplorePage,
  validateSearch: (s) => search.parse(s),
  head: () => ({
    meta: [
      { title: "Explorar chollos de tecnología · BuenChollo Tech" },
      {
        name: "description",
        content:
          "Busca chollos de tecnología por categoría, subcategoría, tienda, precio y descuento mínimo. Encuentra la mejor oferta en segundos.",
      },
      { property: "og:title", content: "Explorar chollos de tecnología" },
      {
        property: "og:description",
        content:
          "Filtra por categoría, tienda, precio y descuento. Encuentra el chollo que buscas.",
      },
      { property: "og:url", content: `${SITE_URL}/explorar` },
      { property: "og:type", content: "website" },
      { name: "robots", content: "noindex, follow" },
    ],
    links: [{ rel: "canonical", href: `${SITE_URL}/explorar` }],
  }),
});

function ExplorePage() {
  const { user } = useAuth();
  const params = Route.useSearch();
  const nav = Route.useNavigate();
  const [deals, setDeals] = useState<DealCardData[]>([]);
  const [stores, setStores] = useState<Store[]>([]);
  const [cats, setCats] = useState<Category[]>([]);
  const [subs, setSubs] = useState<Category[]>([]);
  const [filtersReady, setFiltersReady] = useState(false);
  const [favIds, setFavIds] = useState<Set<string>>(new Set());
  const [loading, setLoading] = useState(true);
  const [tooManySearches, setTooManySearches] = useState(false);
  const [failed, setFailed] = useState(false);
  const [total, setTotal] = useState(0);
  const [totalPages, setTotalPages] = useState(1);
  const [clears, setClears] = useState(0);
  const requestedPage = params.page ?? 1;
  const query = params.q?.trim();
  const filtered = [params.cat, params.sub, params.store, params.min, params.max, params.disc].some(
    (value) => value != null && value !== "",
  );
  // Solo se puede decir que no lo tenemos si se ha buscado en todo el catálogo.
  const noDealsTitle = failed
    ? "¿Miramos en otras tiendas?"
    : filtered
      ? "No hay chollos con estos filtros"
      : "No lo tenemos entre nuestros chollos";
  const currentPage = Math.min(requestedPage, totalPages);
  const resultsRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    Promise.all([storesService.getAll(), categoriesService.getAll()])
      .then(([s, c]) => {
        setStores(s);
        setCats(c.filter((x) => !x.parent_id));
        setSubs(c.filter((x) => !!x.parent_id));
        setFiltersReady(true);
      })
      .catch((error) => {
        logError("Error cargando filtros de explorar", error);
        setFiltersReady(true);
      });
  }, []);

  // Los enlaces compartibles usan slugs legibles, pero la API filtra por UUID.
  // También aceptamos UUIDs para no romper URLs antiguas.
  const selectedCat = params.cat
    ? cats.find((category) => category.slug === params.cat || category.id === params.cat)
    : undefined;
  const filteredSubs = selectedCat
    ? subs.filter((subcategory) => subcategory.parent_id === selectedCat.id)
    : [];
  const selectedSub = params.sub
    ? filteredSubs.find(
        (subcategory) => subcategory.slug === params.sub || subcategory.id === params.sub,
      )
    : undefined;
  // Hasta que llegan las categorías no se sabe qué UUID pedir.
  const waitingForCategories = Boolean(params.cat) && !filtersReady;

  useEffect(() => {
    setLoading(true);
    if (waitingForCategories) return;
    let cancelled = false;
    dealsService
      .getPage({
        category_id: selectedCat?.id,
        subcategory_id: selectedSub?.id,
        store_id: params.store,
        search: params.q,
        min_price: params.min,
        max_price: params.max,
        min_discount: params.disc,
        sort: sortOf(params.sort),
        // Buscar por texto encuentra también las fichas «Sin oferta» (siguen
        // publicadas); el servidor las devuelve detrás de las vigentes.
        include_expired: includesNoOffer(params),
        page: requestedPage,
        page_size: PAGE_SIZE,
      })
      .then((data) => {
        if (cancelled) return;
        setTooManySearches(false);
        setFailed(false);
        setDeals(data.items);
        setTotal(data.total);
        setTotalPages(data.total_pages);
        if (data.page !== requestedPage) {
          void nav({
            search: { ...params, page: data.page === 1 ? undefined : data.page },
            replace: true,
          });
        }
      })
      .catch((error) => {
        if (cancelled) return;
        logError("Error buscando chollos en explorar", error);
        setTooManySearches(error instanceof ApiError && error.status === 429);
        setFailed(true);
        setDeals([]);
        setTotal(0);
        setTotalPages(1);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [waitingForCategories, nav, params, requestedPage, selectedCat?.id, selectedSub?.id]);

  useEffect(() => {
    if (!user) {
      setFavIds(new Set());
      return;
    }
    favoritesApi
      .getFavorites()
      .then((favs) => setFavIds(new Set(favs.map((d) => d.id))))
      .catch(() => setFavIds(new Set()));
  }, [user]);

  const update = (patch: Partial<ExplorarSearch>) =>
    nav({ search: { ...params, ...patch, page: undefined } });

  /** Filtro escrito a mano: parte de la URL del momento, que ha podido cambiar
   *  mientras se escribía, y no añade un paso al botón Atrás. */
  const updateTyped = (patch: Partial<ExplorarSearch>) =>
    void nav({ search: (prev) => ({ ...prev, ...patch, page: undefined }), replace: true });

  const changePage = (nextPage: number) => {
    if (loading || nextPage < 1 || nextPage > totalPages || nextPage === currentPage) return;
    void nav({ search: { ...params, page: nextPage === 1 ? undefined : nextPage } });
    const resultsTop = resultsRef.current?.getBoundingClientRect().top;
    if (resultsTop != null) {
      window.scrollTo({ top: Math.max(0, window.scrollY + resultsTop - 96), behavior: "smooth" });
    }
  };

  return (
    <Layout>
      <div className="max-w-7xl mx-auto px-4 sm:px-6 py-8">
        <div className="font-mono text-cyan-glow text-xs mb-2">&gt; EXPLORAR CHOLLOS</div>
        <h1 className="text-3xl sm:text-4xl font-bold tracking-tighter mb-6 break-words">
          Todos los chollos {params.q && <span className="text-cyan-glow">/ "{params.q}"</span>}
        </h1>

        <div className="grid grid-cols-[minmax(0,1fr)] lg:grid-cols-[260px_minmax(0,1fr)] gap-8">
          {/* Filtros */}
          <aside className="rounded-xl bg-surface-800 border border-surface-700 p-5 h-fit space-y-5">
            <div>
              <label
                htmlFor="filter-cat"
                className="block font-mono text-xs uppercase text-cyan-glow mb-2"
              >
                Categoría
              </label>
              <select
                id="filter-cat"
                value={selectedCat?.slug ?? ""}
                onChange={(e) => update({ cat: e.target.value || undefined, sub: undefined })}
                className="w-full rounded-lg bg-surface-900 border border-surface-700 px-2 py-2 text-sm font-mono"
              >
                <option value="">Todas</option>
                {cats.map((c) => (
                  <option key={c.id} value={c.slug}>
                    {c.name}
                  </option>
                ))}
              </select>
            </div>
            {selectedCat && filteredSubs.length > 0 && (
              <div>
                <label
                  htmlFor="filter-sub"
                  className="block font-mono text-xs uppercase text-cyan-glow mb-2"
                >
                  Subcategoría
                </label>
                <select
                  id="filter-sub"
                  value={selectedSub?.slug ?? ""}
                  onChange={(e) => update({ sub: e.target.value || undefined })}
                  className="w-full rounded-lg bg-surface-900 border border-surface-700 px-2 py-2 text-sm font-mono"
                >
                  <option value="">Todas</option>
                  {filteredSubs.map((s) => (
                    <option key={s.id} value={s.slug}>
                      {s.name}
                    </option>
                  ))}
                </select>
              </div>
            )}
            <div>
              <label
                htmlFor="filter-store"
                className="block font-mono text-xs uppercase text-cyan-glow mb-2"
              >
                Tienda
              </label>
              <select
                id="filter-store"
                value={params.store ?? ""}
                onChange={(e) => update({ store: e.target.value || undefined })}
                className="w-full rounded-lg bg-surface-900 border border-surface-700 px-2 py-2 text-sm font-mono"
              >
                <option value="">Todas</option>
                {stores.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <span
                id="filter-price-label"
                className="block font-mono text-xs uppercase text-cyan-glow mb-2"
              >
                Precio (€)
              </span>
              <div className="flex gap-2">
                <NumberFilter
                  key={`min-${clears}`}
                  id="filter-min"
                  aria-labelledby="filter-price-label"
                  aria-label="Precio mínimo en euros"
                  placeholder="Min"
                  value={params.min}
                  onCommit={(min) => updateTyped({ min })}
                />
                <NumberFilter
                  key={`max-${clears}`}
                  id="filter-max"
                  aria-labelledby="filter-price-label"
                  aria-label="Precio máximo en euros"
                  placeholder="Max"
                  value={params.max}
                  onCommit={(max) => updateTyped({ max })}
                />
              </div>
              {params.min != null && params.max != null && params.max < params.min && (
                <p className="text-alert-red text-xs font-mono mt-1">Max debe ser ≥ Min</p>
              )}
            </div>
            <div>
              <label
                htmlFor="filter-disc"
                className="block font-mono text-xs uppercase text-cyan-glow mb-2"
              >
                Descuento mín. %
              </label>
              <NumberFilter
                key={`disc-${clears}`}
                id="filter-disc"
                max={99}
                placeholder="Ej: 30"
                value={params.disc}
                onCommit={(disc) => updateTyped({ disc })}
              />
            </div>
            <button
              onClick={() => {
                setClears((n) => n + 1);
                void nav({ search: {} });
              }}
              className="w-full rounded-lg font-mono text-xs border border-surface-700 py-2 hover:border-alert-red hover:text-alert-red transition-colors"
            >
              LIMPIAR FILTROS
            </button>
          </aside>

          {/* Resultados */}
          <div ref={resultsRef}>
            <div className="flex items-center justify-between mb-4">
              <span className="font-mono text-xs text-muted-foreground">
                {loading ? "CARGANDO..." : failed ? "" : `${total} RESULTADOS`}
              </span>
              <select
                aria-label="Ordenar por"
                value={sortOf(params.sort)}
                onChange={(e) => update({ sort: e.target.value as ExplorarSearch["sort"] })}
                className="rounded-lg bg-surface-900 border border-surface-700 px-2 py-2 text-sm font-mono"
              >
                <option value="recent">Más recientes</option>
                <option value="discount">Mayor descuento</option>
                <option value="price_asc">Precio más bajo</option>
              </select>
            </div>
            {deals.length === 0 && !loading ? (
              <div
                role="status"
                className="text-center py-16 text-muted-foreground font-mono text-sm"
              >
                {tooManySearches
                  ? "Has hecho muchas búsquedas seguidas. Espera un momento y vuelve a intentarlo."
                  : failed
                    ? "No hemos podido cargar los chollos. Vuelve a intentarlo en un momento."
                    : "SIN RESULTADOS · prueba con otros filtros"}
              </div>
            ) : (
              <>
                <DealResults deals={deals} favIds={favIds} loading={loading} />
                <div className="mt-8 border-t border-surface-700 pt-6">
                  <DealPagination
                    currentPage={currentPage}
                    totalPages={totalPages}
                    loading={loading}
                    onPageChange={changePage}
                  />
                </div>
              </>
            )}
            {query && !tooManySearches && (
              <StoreSearch
                key={query}
                query={query}
                highlight={deals.length === 0 ? noDealsTitle : undefined}
                ready={!waitingForCategories && !loading}
              />
            )}
          </div>
        </div>
      </div>
    </Layout>
  );
}
