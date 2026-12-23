import { apiClient, ApiError } from "./client";
import type { SitemapDeal } from "@/lib/sitemap";
import type { DealCardData } from "@/features/deals/components/DealCard";

/** Body que envía el backend cuando un POST/PUT de deal choca con un
 *  external_id ya existente. Status HTTP 409, code === "DUPLICATE_DEAL". */
export interface DuplicateDealErrorBody {
  code: "DUPLICATE_DEAL";
  detail: string;
  existing_deal: ExistingDealConflict;
}

/** Chollo con el que choca. `state` y sus fechas solo vienen del autorrelleno:
 *  `scheduled` (publicación pendiente) o `published` (en la web). */
export interface ExistingDealConflict {
  id: string;
  slug: string;
  title: string;
  state?: "scheduled" | "published";
  scheduled_at?: string | null;
  published_at?: string | null;
}

/** Type guard: detecta si un error capturado es el conflicto de duplicado
 *  que el admin debe resolver con el diálogo de sobrescribir/editar. */
export function isDuplicateDealError(err: unknown): err is ApiError & {
  data: DuplicateDealErrorBody;
} {
  return (
    err instanceof ApiError &&
    err.status === 409 &&
    err.data !== null &&
    (err.data as { code?: unknown }).code === "DUPLICATE_DEAL"
  );
}

export interface VoteResponse {
  temperature: number;
  votes_up: number;
  votes_down: number;
  my_vote: number;
}

export interface DealPageResponse {
  items: DealCardData[];
  page: number;
  page_size: number;
  total: number;
  total_pages: number;
}

export interface DealSearchParams {
  category_id?: string;
  subcategory_id?: string;
  store_id?: string;
  search?: string;
  min_price?: number;
  max_price?: number;
  min_discount?: number;
  sort?: "recent" | "popular" | "discount" | "price_asc";
  limit?: number;
  offset?: number;
  /** Con `search`: incluye también las fichas «Sin oferta», detrás de las vigentes. */
  include_expired?: boolean;
}

function appendDealFilters(queryParams: URLSearchParams, params?: DealSearchParams) {
  if (params?.category_id) queryParams.append("category_id", params.category_id);
  if (params?.subcategory_id) queryParams.append("subcategory_id", params.subcategory_id);
  if (params?.store_id) queryParams.append("store_id", params.store_id);
  if (params?.search) queryParams.append("search", params.search);
  if (params?.min_price != null) queryParams.append("min_price", params.min_price.toString());
  if (params?.max_price != null) queryParams.append("max_price", params.max_price.toString());
  if (params?.min_discount != null)
    queryParams.append("min_discount", params.min_discount.toString());
  if (params?.sort) queryParams.append("sort", params.sort);
  if (params?.include_expired) queryParams.append("include_expired", "true");
  if (params?.limit != null) queryParams.append("limit", params.limit.toString());
  if (params?.offset != null && params.offset > 0)
    queryParams.append("offset", params.offset.toString());
}

function searchDealsRequest(params?: DealSearchParams): Promise<DealCardData[]> {
  const queryParams = new URLSearchParams();
  appendDealFilters(queryParams, params);
  const qs = queryParams.toString();
  return apiClient.get<DealCardData[]>(qs ? `/deals?${qs}` : "/deals");
}

let weeklyTopCache: { at: number; limit: number; request: Promise<DealCardData[]> } | null = null;

type DealPageParams = Omit<DealSearchParams, "limit" | "offset"> & {
  sort: "recent" | "popular" | "discount" | "price_asc";
  page: number;
  page_size?: number;
};

function sortDealsStable(deals: DealCardData[], sort: DealPageParams["sort"]): DealCardData[] {
  const byPublishedAndId = (a: DealCardData, b: DealCardData) =>
    new Date(b.published_at).getTime() - new Date(a.published_at).getTime() ||
    b.id.localeCompare(a.id);

  return [...deals].sort((a, b) => {
    if (sort === "popular") return b.temperature - a.temperature || byPublishedAndId(a, b);
    if (sort === "discount")
      return (
        (b.discount_percentage ?? -1) - (a.discount_percentage ?? -1) || byPublishedAndId(a, b)
      );
    if (sort === "price_asc") return a.current_price - b.current_price || byPublishedAndId(a, b);
    return byPublishedAndId(a, b);
  });
}

async function getLegacyDealPage(params: DealPageParams): Promise<DealPageResponse> {
  const { page, page_size: requestedPageSize, ...filters } = params;
  const pageSize = requestedPageSize ?? 30;
  const batchSize = 100;
  const allDeals: DealCardData[] = [];

  for (let offset = 0; ; offset += batchSize) {
    const batch = await searchDealsRequest({ ...filters, limit: batchSize, offset });
    allDeals.push(...batch);
    if (batch.length < batchSize) break;
  }

  const sorted = sortDealsStable(allDeals, params.sort);
  const totalPages = Math.max(1, Math.ceil(sorted.length / pageSize));
  const currentPage = Math.min(Math.max(page, 1), totalPages);
  const start = (currentPage - 1) * pageSize;

  return {
    items: sorted.slice(start, start + pageSize),
    page: currentPage,
    page_size: pageSize,
    total: sorted.length,
    total_pages: totalPages,
  };
}

export interface DealDetailData extends DealCardData {
  description: string | null;
  short_description: string | null;
  affiliate_url: string | null;
  status: string;
  expires_at: string | null;
  scheduled_for?: string | null;
  shipping_info: string | null;
  comment_count: number;
  favorite_count: number;
  votes_up: number;
  votes_down: number;
  click_count: number;
  subcategory?: { name: string; slug: string } | null;
  store_id?: string | null;
  category_id?: string | null;
  subcategory_id?: string | null;
  brand?: string | null;
  external_id?: string | null;
  show_keepa_chart?: boolean;
  aggregate_rating?: number | null;
  review_count?: number | null;
  coupon_code?: string | null;
  /** Catálogo permanente: por qué terminó la oferta (solo si `status` es expired). */
  offer_end_reason?: string | null;
  /** Última comprobación de precio y stock en la tienda. */
  last_price_check_at?: string | null;
  /** Redes de afiliación (Awin / Tradedoubler): procedencia y evidencia del precio. */
  affiliate_program_id?: string | null;
  data_source?: string | null;
  data_provider_updated_at?: string | null;
  data_imported_at?: string | null;
  price_verified_at?: string | null;
  price_reference_type?: string | null;
  price_reference_evidence?: string | null;
  import_snapshot?: Record<string, unknown> | null;
  /** Solo en endpoints admin: borrador del post de Telegram. */
  telegram_text?: string | null;
  /** Solo en endpoints admin: borrador aparcado por el sistema (motivo). */
  parked_reason?: string | null;
}

/** Payload aceptado por POST /deals/admin. Coincide con el schema DealCreate del backend. */
export interface DealCreatePayload {
  title: string;
  slug?: string | null;
  short_description?: string | null;
  description?: string | null;
  image_url?: string | null;
  images?: string[];
  current_price: number;
  previous_price?: number | null;
  discount_percentage?: number | null;
  shipping_info?: string | null;
  coupon_code?: string | null;
  affiliate_url: string;
  store_id?: string | null;
  category_id?: string | null;
  subcategory_id?: string | null;
  brand?: string | null;
  status?: string;
  expires_at?: string | null;
  scheduled_for?: string | null;
  published_at?: string | null;
  source?: string;
  external_id?: string | null;
  show_keepa_chart?: boolean;
  /** Redes de afiliación (Awin / Tradedoubler): procedencia y evidencia del precio. */
  affiliate_program_id?: string | null;
  data_source?: string | null;
  data_provider_updated_at?: string | null;
  data_imported_at?: string | null;
  price_verified_at?: string | null;
  price_reference_type?: string | null;
  price_reference_evidence?: string | null;
  import_snapshot?: Record<string, unknown> | null;
  /** Borrador del post de Telegram (máx. 4096). */
  telegram_text?: string | null;
}

/** Payload aceptado por PUT /deals/admin/{id}. Todos los campos opcionales (parcial). */
export type DealUpdatePayload = Partial<DealCreatePayload>;

export const dealsService = {
  /** URLs del sitemap: chollos activos y sin oferta (catálogo permanente). */
  getSitemap: (): Promise<SitemapDeal[]> => apiClient.get<SitemapDeal[]>("/deals/sitemap"),

  /** Obtiene los chollos más recientes */
  getLatest: (limit = 8): Promise<DealCardData[]> =>
    apiClient.get<DealCardData[]>(`/deals/latest?limit=${limit}`),

  /** Pagina estable del feed principal, ya ordenada en el servidor. */
  getPage: (params: DealPageParams): Promise<DealPageResponse> => {
    const queryParams = new URLSearchParams();
    appendDealFilters(queryParams, params);
    queryParams.set("page", params.page.toString());
    queryParams.set("page_size", (params.page_size ?? 30).toString());
    return apiClient
      .get<DealPageResponse>(`/deals/page?${queryParams.toString()}`)
      .catch((error: unknown) => {
        // Compatibilidad durante el despliegue independiente de la API del NAS.
        // Cuando el endpoint paginado aún no existe, compone la página usando
        // el endpoint antiguo sin volver a limitar el resultado a 48/100 filas.
        if (error instanceof ApiError && error.status === 404) return getLegacyDealPage(params);
        throw error;
      });
  },

  /** «Top de la semana»: activos con más descuento de los últimos 7 días (máx. 10).
   *  Caché de 60 s: no depende de la página del feed, así que paginar no lo repite.
   *  Solo en el navegador: en el Worker la compartirían todos los visitantes. */
  getWeeklyTop: (limit = 10): Promise<DealCardData[]> => {
    if (typeof window === "undefined") {
      return apiClient.get<DealCardData[]>(`/deals/weekly-top?limit=${limit}`);
    }
    const now = Date.now();
    if (!weeklyTopCache || weeklyTopCache.limit !== limit || now - weeklyTopCache.at > 60_000) {
      const request = apiClient.get<DealCardData[]>(`/deals/weekly-top?limit=${limit}`);
      weeklyTopCache = { at: now, limit, request };
      request.catch(() => {
        if (weeklyTopCache?.request === request) weeklyTopCache = null;
      });
    }
    return weeklyTopCache.request;
  },

  /** Chollos activos publicados desde la última visita (píldora «N nuevos»). */
  countNewSince: (since: Date): Promise<number> =>
    apiClient
      .get<{ count: number }>(`/deals/new-count?since=${encodeURIComponent(since.toISOString())}`)
      .then((r) => r.count),

  /** Obtiene un chollo por su slug */
  getBySlug: (slug: string): Promise<DealDetailData> =>
    apiClient.get<DealDetailData>(`/deals/${slug}`),

  /** Busca chollos con paginación opcional */
  search: searchDealsRequest,

  // --- ADMIN ENDPOINTS ---

  /** Listado del panel de admin (más recientes primero), filtrable y paginado. */
  getAdminAll: (
    status?: string,
    limit = 200,
    { q, offset = 0 }: { q?: string; offset?: number } = {},
  ): Promise<DealDetailData[]> => {
    const qs = new URLSearchParams();
    if (status && status !== "all") qs.append("status", status);
    if (q?.trim()) qs.append("q", q.trim());
    qs.append("limit", limit.toString());
    if (offset > 0) qs.append("offset", offset.toString());
    return apiClient.get<DealDetailData[]>(`/deals/admin/all?${qs.toString()}`);
  },

  /** Chollos por estado (`all` = total) con el mismo filtro de texto, para las pestañas del admin. */
  getAdminCounts: (q?: string): Promise<Record<string, number>> => {
    const qs = new URLSearchParams();
    if (q?.trim()) qs.append("q", q.trim());
    return apiClient.get<Record<string, number>>(`/deals/admin/counts?${qs.toString()}`);
  },

  /** Un chollo por id, aunque no esté en el listado admin (que solo trae los más recientes). */
  getAdminById: (id: string): Promise<DealDetailData> =>
    apiClient.get<DealDetailData>(`/deals/admin/${id}`),

  /** Crea un nuevo chollo */
  create: (data: DealCreatePayload): Promise<DealDetailData> =>
    apiClient.post<DealDetailData>(`/deals/admin`, data),

  /** Actualiza un chollo existente */
  update: (id: string, data: DealUpdatePayload): Promise<DealDetailData> =>
    apiClient.put<DealDetailData>(`/deals/admin/${id}`, data),

  /** Elimina un chollo */
  delete: (id: string): Promise<void> => apiClient.delete(`/deals/admin/${id}`),

  // --- VOTOS ---

  /** Vota en un chollo (1 = arriba, -1 = abajo). Repetir el mismo voto lo anula. */
  vote: (dealId: string, vote: 1 | -1): Promise<VoteResponse> =>
    apiClient.post<VoteResponse>(`/deals/${dealId}/vote`, { vote }),

  /** Devuelve el voto actual del usuario para un chollo (-1, 0 o 1) */
  getMyVote: (dealId: string): Promise<number> =>
    apiClient.get<{ my_vote: number }>(`/deals/${dealId}/my-vote`).then((r) => r.my_vote),

  /** Incrementa el contador de clicks (público). Devuelve el nuevo total. */
  trackClick: (dealId: string): Promise<number> =>
    apiClient
      .post<{ click_count: number }>(`/deals/${dealId}/click`, {})
      .then((r) => r.click_count),
};

export const favoritesApi = {
  /** Lista de chollos favoritos del usuario autenticado */
  getFavorites: (): Promise<DealCardData[]> => apiClient.get<DealCardData[]>("/deals/favorites"),

  /** Toggle: añade o elimina el favorito. Devuelve el estado resultante. */
  toggle: (dealId: string): Promise<{ is_favorited: boolean }> =>
    apiClient.post<{ is_favorited: boolean }>(`/deals/${dealId}/favorite`, {}),

  /** Comprueba si un chollo está en favoritos del usuario */
  check: (dealId: string): Promise<boolean> =>
    apiClient
      .get<{ is_favorited: boolean }>(`/deals/${dealId}/favorite`)
      .then((r) => r.is_favorited),
};
