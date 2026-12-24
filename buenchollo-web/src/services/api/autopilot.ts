import { apiClient } from "./client";

export type AutopilotMode = "off" | "test" | "live";

export interface AutopilotQueueItem {
  asin: string;
  title: string;
  brand: string | null;
  family: string;
  price: number;
  previous_price: number;
  discount_pct: number;
  score: number;
  /** De la búsqueda, de un chollo que vuelve a bajar o de uno programado que no salió. */
  origin: "search" | "returned" | "unsent";
  last_published_at: string | null;
}

export interface AutopilotStatus {
  mode: AutopilotMode;
  mode_changed_at: string | null;
  missing: string[];
  interval_minutes: number;
  start_hour: number;
  end_hour: number;
  min_discount: number;
  min_discount_expensive: number;
  expensive_from: number;
  max_discount: number;
  min_price: number;
  similar_hours: number;
  queue_size: number;
  queue: AutopilotQueueItem[];
  published_today: number;
  last_published_at: string | null;
  amazon_calls: number;
  amazon_limit: number;
  amazon_paused_until: string | null;
  test_sent: number;
  test_limit: number;
  last_discovery_at: string | null;
  heartbeat_at: string | null;
  failing_since: string | null;
  last_failure: string | null;
  last_failure_at: string | null;
  filter_days: number;
  filters: {
    seen: number;
    passed: number;
    filters: { reason: string; total: number; only_this: number }[];
  };
  brands: string[];
  custom_brands: boolean;
}

export const autopilotApi = {
  status: (): Promise<AutopilotStatus> => apiClient.get("/autopilot/admin/status"),
  setMode: (mode: AutopilotMode): Promise<AutopilotStatus> =>
    apiClient.put("/autopilot/admin/mode", { mode }),
  /** `null` vuelve a la lista de fábrica. */
  setBrands: (brands: string[] | null): Promise<AutopilotStatus> =>
    apiClient.put("/autopilot/admin/brands", { brands }),
};
