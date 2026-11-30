/** Buscador y pestañas de estado (con recuento) del listado admin de chollos. */
import { Search, X } from "lucide-react";
import { DEAL_STATUS_OPTIONS } from "@/lib/constants";

interface Props {
  readonly search: string;
  readonly onSearch: (value: string) => void;
  readonly status: string;
  readonly onStatus: (value: string) => void;
  readonly counts: Record<string, number>;
  readonly shown: number;
  readonly loading: boolean;
}

export function AdminDealsFilters({
  search,
  onSearch,
  status,
  onStatus,
  counts,
  shown,
  loading,
}: Props) {
  const total = counts[status] ?? 0;
  return (
    <div className="mb-3 flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-3">
        <label className="relative flex-1 min-w-[220px]">
          <span className="sr-only">Buscar chollos por nombre o marca</span>
          <Search
            className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground"
            aria-hidden="true"
          />
          <input
            type="search"
            value={search}
            onChange={(e) => onSearch(e.target.value)}
            placeholder="Buscar por nombre o marca…"
            maxLength={120}
            className="w-full bg-surface-900 border border-surface-700 py-2 pl-9 pr-9 text-sm outline-none focus:border-cyan-glow"
          />
          {search && (
            <button
              type="button"
              onClick={() => onSearch("")}
              className="absolute right-2 top-1/2 -translate-y-1/2 p-1 text-muted-foreground hover:text-foreground"
              aria-label="Borrar búsqueda"
            >
              <X className="size-4" />
            </button>
          )}
        </label>
        <p className="font-mono text-xs text-muted-foreground" aria-live="polite">
          {loading ? "Cargando…" : `${shown} de ${total}`}
        </p>
      </div>
      <div role="group" aria-label="Filtrar por estado" className="flex flex-wrap gap-2">
        {DEAL_STATUS_OPTIONS.map((o) => {
          const active = o.value === status;
          return (
            <button
              key={o.value}
              type="button"
              aria-pressed={active}
              onClick={() => onStatus(o.value)}
              className={`font-mono text-xs uppercase px-3 py-1.5 border transition-colors ${
                active
                  ? "border-cyan-glow bg-cyan-glow/15 text-cyan-glow"
                  : "border-surface-700 text-muted-foreground hover:border-cyan-glow/60 hover:text-foreground"
              }`}
            >
              {o.label} <span className="opacity-70">{counts[o.value] ?? 0}</span>
            </button>
          );
        })}
      </div>
    </div>
  );
}
