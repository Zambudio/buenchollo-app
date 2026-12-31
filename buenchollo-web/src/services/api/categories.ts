import { apiClient } from "./client";

export interface Category {
  id: string;
  name: string;
  slug: string;
  icon: string | null;
  display_order: number;
  parent_id?: string | null;
  /** Intro SEO editable de la página de la categoría. */
  description?: string | null;
  cover_image_url?: string | null;
  /** Solo en el panel: `deal`, `amazon` o `manual`. */
  cover_source?: string | null;
}

export interface CategoryCreatePayload {
  name: string;
  slug: string;
  icon?: string | null;
  display_order?: number;
  parent_id?: string | null;
  is_active?: boolean;
}

/** Edición desde el panel: `cover_mode: "auto"` devuelve la portada al refresco
 *  automático; una `cover_image_url` la fija a mano. */
export interface CategoryAdminUpdate {
  description?: string | null;
  cover_image_url?: string;
  cover_mode?: "auto";
}

export interface OverviewDeal {
  title: string;
  slug: string;
  image_url: string | null;
  current_price: number | null;
  previous_price: number | null;
  discount_percentage: number | null;
  /** Con «amazon_list_price», `previous_price` es solo el PVP recomendado. */
  price_reference_type?: string | null;
  store_name: string | null;
}

/** Fila de `GET /categories/overview`: todo lo que pintan las vistas de categorías. */
export interface CategoryOverview {
  id: string;
  name: string;
  slug: string;
  parent_id: string | null;
  display_order: number;
  intro: string | null;
  cover_image_url: string | null;
  /** Portada fijada en el panel: manda sobre las fotos de los chollos. */
  cover_is_manual?: boolean;
  /** Icono del menú lateral (clave de lucide, p. ej. `headphones`). */
  icon?: string | null;
  active_count: number;
  /** Activos más fichas sin oferta. Falta con una API anterior: usa `catalogCount`. */
  catalog_count?: number;
  max_discount: number | null;
  top_deals: OverviewDeal[];
}

export interface CoverRefreshResult {
  from_deals: number;
  from_amazon: number;
  still_missing: string[];
}

export const categoriesService = {
  getAll: (): Promise<Category[]> => apiClient.get<Category[]>("/categories"),

  getBySlug: (slug: string): Promise<Category> => apiClient.get<Category>(`/categories/${slug}`),

  overview: (): Promise<CategoryOverview[]> =>
    apiClient.get<CategoryOverview[]>("/categories/overview"),

  getAdminAll: (): Promise<Category[]> => apiClient.get<Category[]>("/categories/admin/all"),

  create: (data: CategoryCreatePayload): Promise<Category> =>
    apiClient.post<Category>("/categories/admin", data),

  update: (id: string, data: CategoryAdminUpdate): Promise<Category> =>
    apiClient.patch<Category>(`/categories/admin/${id}`, data),

  refreshCovers: (): Promise<CoverRefreshResult> =>
    apiClient.post<CoverRefreshResult>("/categories/admin/covers/refresh", {}),

  delete: (id: string): Promise<void> => apiClient.delete(`/categories/admin/${id}`),
};
