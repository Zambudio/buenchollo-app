/** Columna «Estado» del listado admin de chollos, en una sola línea. */
import type { DealDetailData } from "@/services/api/deals";
import { formatRelativeTime, TIME_ZONE } from "@/lib/format";
import { REASON_LABEL } from "@/features/admin/lib/price-check";

/** Fecha y hora en una línea («30/11/26 23:59»), en hora de Madrid. */
export function formatShortDateTime(iso: string): string {
  return new Date(iso).toLocaleString("es-ES", {
    timeZone: TIME_ZONE,
    day: "2-digit",
    month: "2-digit",
    year: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

/** Detalle del estado en una sola línea: motivo (sin oferta o borrador
 *  aparcado por el sistema) y antigüedad del precio comprobado. */
export function statusDetail(d: DealDetailData): string | null {
  const parts: string[] = [];
  if (d.status === "expired" && d.offer_end_reason) {
    parts.push(REASON_LABEL[d.offer_end_reason] ?? d.offer_end_reason);
  }
  if (d.status === "draft" && d.parked_reason) {
    parts.push(`Aparcado · ${REASON_LABEL[d.parked_reason] ?? d.parked_reason}`);
  }
  if (d.last_price_check_at) {
    parts.push(`comprobado ${formatRelativeTime(d.last_price_check_at)}`);
  }
  if (!parts.length) return null;
  const text = parts.join(" · ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}
