import { apiClient } from "./client";

export type StoreStatus = "ok" | "empty" | "limit" | "unavailable";

export interface AmazonOffer {
  title: string;
  url: string;
  click_token: string;
  new_price: string | null;
  used_price: string | null;
  /** `new_price` es entonces el precio reacondicionado. */
  refurbished: boolean;
  image_url: string | null;
}

export interface OtherOffer {
  store: string;
  store_name: string;
  title: string;
  url: string;
  click_token: string;
  price: string;
  /** Se suma al precio: "0" si es gratis, null si la tienda no lo dice. */
  shipping: string | null;
  /** null: la tienda no informa de si le queda. */
  in_stock: boolean | null;
  refurbished: boolean;
  /** Hay que avisar de que la disponibilidad y el envío se confirman en la tienda. */
  unconfirmed?: boolean;
  updated_at: string | null;
}

export interface OtherStore {
  key: string;
  name: string;
  /** incomplete: nada que enseñar, pero sin haber podido mirar todo su catálogo. */
  status: StoreStatus | "incomplete";
  updated_at: string | null;
}

export interface StoreSearchResult {
  query: string;
  amazon: { status: StoreStatus; checked_at: string | null; offers: AmazonOffer[] };
  stores: OtherStore[];
  offers: OtherOffer[];
}

export const storeSearchService = {
  status: () => apiClient.get<{ enabled: boolean }>("/store-search/status"),

  search: (query: string, signal: AbortSignal) =>
    apiClient.post<StoreSearchResult>("/store-search", { query }, { signal }),

  /** Cuenta el clic sin frenar ni desviar el enlace, que va directo a la tienda. */
  trackClick: (store: string, offer: { url: string; click_token: string }) => {
    apiClient
      .post(
        "/store-search/click",
        { store, url: offer.url, token: offer.click_token },
        { keepalive: true },
      )
      .catch(() => undefined);
  },
};
