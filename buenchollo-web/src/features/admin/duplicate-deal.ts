import type { ExistingDealConflict } from "@/services/api/deals";

const DAY_MS = 24 * 60 * 60 * 1000;

/** «publicado hoy / hace 1 día / hace N días» desde su última publicación. */
export function publishedAgo(publishedAt: string | null | undefined, now = new Date()): string {
  const time = publishedAt ? new Date(publishedAt).getTime() : Number.NaN;
  if (Number.isNaN(time)) return "publicado";
  const days = Math.max(0, Math.floor((now.getTime() - time) / DAY_MS));
  if (days === 0) return "publicado hoy";
  return days === 1 ? "publicado hace 1 día" : `publicado hace ${days} días`;
}

/** Fecha y hora de publicación programada, en hora de España. */
export function scheduledFor(scheduledAt: string | null | undefined): string | null {
  const date = scheduledAt ? new Date(scheduledAt) : null;
  if (!date || Number.isNaN(date.getTime())) return null;
  const day = new Intl.DateTimeFormat("es-ES", {
    weekday: "long",
    day: "numeric",
    month: "long",
    timeZone: "Europe/Madrid",
  }).format(date);
  const time = new Intl.DateTimeFormat("es-ES", {
    hour: "2-digit",
    minute: "2-digit",
    timeZone: "Europe/Madrid",
  }).format(date);
  return `${day} a las ${time}`;
}

/** Texto del aviso de duplicado según el estado del chollo existente. */
export function duplicateMessage(existing: ExistingDealConflict, now = new Date()): string {
  if (existing.state === "scheduled") {
    const when = scheduledFor(existing.scheduled_at);
    return when
      ? `«${existing.title}» ya está programado para el ${when}. No se puede programar otra vez.`
      : `«${existing.title}» ya tiene una publicación programada. No se puede programar otra vez.`;
  }
  if (existing.state === "published") {
    return `«${existing.title}» ya está ${publishedAgo(existing.published_at, now)}. Puedes programarlo de nuevo con los datos que acabas de traer.`;
  }
  return `Ya existe el chollo «${existing.title}» con este ASIN. ¿Qué quieres hacer?`;
}
