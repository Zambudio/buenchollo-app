/** Publicaciones de Telegram que no salieron o que no se sabe si salieron. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Check, Loader2 } from "lucide-react";
import { toast } from "sonner";
import { type TelegramDoubt, telegramApi } from "@/services/api/telegram";

const KEY = ["admin", "telegram-doubts"] as const;

const STATUS: Record<TelegramDoubt["state"], string> = {
  no_salio: "No ha salido. Publícalo otra vez si sigue interesando.",
  sin_confirmar:
    "No se sabe si salió. Míralo en el canal y márcalo como revisado antes de repetirlo.",
  dudoso: "Comprobando si salió. No lo repitas todavía.",
};

const SOURCE: Record<TelegramDoubt["source"], string> = {
  panel: "Desde el panel",
  scheduled: "Programada",
  auto: "Automática",
};

function when(date: string) {
  return new Date(date).toLocaleString("es-ES", {
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function TelegramDoubtsNotice({ enabled }: { readonly enabled: boolean }) {
  const client = useQueryClient();
  const { data = [] } = useQuery({
    queryKey: KEY,
    queryFn: () => telegramApi.listDoubts(),
    enabled,
    refetchInterval: 60_000,
  });
  const review = useMutation({
    mutationFn: (key: string) => telegramApi.reviewDoubt(key),
    onError: () => toast.error("No se ha podido quitar. Inténtalo otra vez."),
    onSettled: () => client.invalidateQueries({ queryKey: KEY }),
  });

  if (!enabled || data.length === 0) return null;
  return (
    <section
      aria-labelledby="telegram-doubts-title"
      className="mb-6 border border-amber-500/50 bg-amber-500/10 p-4"
    >
      <h2
        id="telegram-doubts-title"
        className="flex items-center gap-2 text-sm font-bold text-amber-800 dark:text-amber-300"
      >
        <AlertTriangle className="size-4 shrink-0" aria-hidden />
        Telegram: {data.length} {data.length === 1 ? "publicación" : "publicaciones"} por revisar
      </h2>
      <ul className="mt-2 max-h-80 divide-y divide-amber-500/30 overflow-y-auto">
        {data.map((doubt) => (
          <li
            key={doubt.key}
            className="flex flex-col gap-2 py-3 sm:flex-row sm:items-center sm:justify-between sm:gap-4"
          >
            <div className="min-w-0">
              <p className="text-sm font-medium break-words">{doubt.title}</p>
              <p className="text-xs text-muted-foreground">
                {STATUS[doubt.state]} {SOURCE[doubt.source]}, {when(doubt.created_at)}.
              </p>
            </div>
            {doubt.state === "dudoso" ? (
              <Loader2
                className="size-4 shrink-0 text-amber-600 motion-safe:animate-spin"
                aria-hidden
              />
            ) : (
              <button
                type="button"
                onClick={() => review.mutate(doubt.key)}
                disabled={review.isPending}
                aria-label={`Marcar como revisada: ${doubt.title}`}
                className="inline-flex min-h-11 shrink-0 items-center justify-center gap-1.5 border border-amber-500/60 px-3 font-mono text-xs uppercase hover:bg-amber-500/20 disabled:opacity-50 sm:min-h-9"
              >
                <Check className="size-4" aria-hidden /> Revisada
              </button>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
