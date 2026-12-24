import { useEffect, useRef, useState } from "react";

/** Espera tras la última tecla: sin ella, «1500» serían cuatro búsquedas. */
const DELAY_MS = 400;

/** Entero >= 0, limitado a `max`; vacío o no válido, `undefined`. */
function parseNonNeg(v: string, max?: number): number | undefined {
  if (v === "") return undefined;
  const n = Math.floor(Number(v));
  if (!Number.isFinite(n) || n < 0) return undefined;
  return max != null ? Math.min(n, max) : n;
}

interface Props {
  id: string;
  placeholder: string;
  max?: number;
  value: number | undefined;
  onCommit: (value: number | undefined) => void;
  "aria-label"?: string;
  "aria-labelledby"?: string;
}

/** Filtro numérico de /explorar: avisa cuando se deja de escribir. */
export function NumberFilter({ value, max, onCommit, ...input }: Props) {
  const [draft, setDraft] = useState(value);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const committed = useRef(value);

  // La URL ha cambiado por otra vía (Atrás, un enlace): manda sobre lo escrito.
  useEffect(() => {
    if (value === committed.current) return;
    committed.current = value;
    clearTimeout(timer.current);
    setDraft(value);
  }, [value]);

  useEffect(() => () => clearTimeout(timer.current), []);

  const change = (next: number | undefined) => {
    setDraft(next);
    clearTimeout(timer.current);
    timer.current = setTimeout(() => {
      if (next === committed.current) return;
      committed.current = next;
      onCommit(next);
    }, DELAY_MS);
  };

  return (
    <input
      {...input}
      type="number"
      min={0}
      max={max}
      step={1}
      inputMode="numeric"
      value={draft ?? ""}
      onKeyDown={(e) => {
        if (e.key === "-" || e.key === "e" || e.key === "+") e.preventDefault();
      }}
      onChange={(e) => change(parseNonNeg(e.target.value, max))}
      className="w-full rounded-lg bg-surface-900 border border-surface-700 px-2 py-2 text-sm font-mono"
    />
  );
}
