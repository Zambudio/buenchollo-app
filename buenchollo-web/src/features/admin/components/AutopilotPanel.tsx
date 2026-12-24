import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";

import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { errorMessage } from "@/lib/errors";
import { formatDateTime, formatPrice } from "@/lib/format";
import { autopilotApi, type AutopilotMode, type AutopilotStatus } from "@/services/api/autopilot";
import { adminInputCls } from "../deal-form";

const QUERY_KEY = ["admin", "autopilot"];

const MODES: { mode: AutopilotMode; label: string; help: string }[] = [
  { mode: "off", label: "Apagado", help: "No busca, no programa y no envía nada." },
  { mode: "test", label: "Prueba", help: "Envía ejemplos solo al canal Admin. No publica nada." },
  { mode: "live", label: "En marcha", help: "Publica en el canal, la web y todas las redes." },
];

/** Motivos de descarte del backend (`deal_autopilot/domain/rules.py`). */
const FILTER_LABELS: Record<string, string> = {
  sin_precio: "Sin precio",
  sin_precio_anterior: "Sin precio anterior",
  sin_imagen: "Sin foto",
  sin_stock: "Sin stock",
  no_nuevo: "No es nuevo",
  no_amazon: "No lo gestiona Amazon",
  precio_bajo: "Precio demasiado bajo",
  descuento_bajo: "Descuento insuficiente",
  descuento_excesivo: "Descuento superior al máximo",
  descuento_incoherente: "Descuento que no cuadra",
  referencia_inflada: "Precio anterior inflado",
  no_mejora_historial: "Ha estado más barato",
  marca_no_admitida: "Marca no admitida",
  accesorio_o_recambio: "Accesorio o recambio",
  titulo_en_otro_idioma: "Título en otro idioma",
  termina_pronto: "Termina en menos de 2 horas",
  cambio_de_vendedor: "Cambio de vendedor",
  repetido: "Ya publicado o programado",
};

/** Chollos del dueño que vuelven a la cola; los de la búsqueda no llevan etiqueta. */
const RETURN_LABELS: Record<string, string> = {
  returned: "Vuelve a bajar",
  unsent: "Programado que no salió",
};

const moment = (value: string | null) => (value ? formatDateTime(value) : "nunca");

const sectionCls = "bg-surface-800 border border-surface-700 p-4 sm:p-5";
const titleCls = "font-mono text-xs uppercase text-cyan-glow";

export function AutopilotPanel() {
  const client = useQueryClient();
  const { data, isLoading, isError } = useQuery({
    queryKey: QUERY_KEY,
    queryFn: autopilotApi.status,
    refetchInterval: 60_000,
  });
  const [confirming, setConfirming] = useState(false);
  const save = useMutation({
    mutationFn: autopilotApi.setMode,
    onSuccess: (status) => {
      client.setQueryData(QUERY_KEY, status);
      toast.success(
        `Publicación automática: ${MODES.find((m) => m.mode === status.mode)?.label.toLowerCase()}`,
      );
    },
    onError: (error) => toast.error(errorMessage(error, "No se pudo cambiar el modo")),
  });

  const choose = (mode: AutopilotMode) =>
    mode === "live" ? setConfirming(true) : save.mutate(mode);

  if (isLoading) return <Skeleton className="h-64 w-full" />;
  if (!data)
    return (
      <div className="text-center py-12 border border-red-500/30 bg-red-500/5 text-red-700 dark:text-red-400">
        Error al cargar la publicación automática.
      </div>
    );

  return (
    <div className="space-y-6">
      <h2 className="font-mono text-sm uppercase text-cyan-glow">Publicación automática</h2>
      {isError && (
        <p role="status" className="text-sm text-alert-red">
          No se ha podido actualizar: los datos pueden no estar al día.
        </p>
      )}

      <section className={sectionCls}>
        <div className="grid gap-2 sm:grid-cols-3" role="group" aria-label="Modo">
          {MODES.map(({ mode, label, help }) => {
            const active = data.mode === mode;
            // «Prueba» se puede volver a pulsar: empieza otra tanda.
            const disabled =
              save.isPending ||
              (active && mode !== "test") ||
              (mode !== "off" && data.missing.length > 0);
            return (
              <button
                key={mode}
                type="button"
                aria-pressed={active}
                disabled={disabled}
                onClick={() => choose(mode)}
                className={`border p-3 text-left min-h-20 disabled:cursor-not-allowed ${
                  active
                    ? "border-cyan-glow bg-cyan-glow/10"
                    : "border-surface-600 hover:border-cyan-glow disabled:opacity-50"
                }`}
              >
                <span className="font-mono text-sm font-bold uppercase">
                  {active ? "● " : ""}
                  {label}
                </span>
                <span className="mt-1 block text-xs text-muted-foreground">{help}</span>
              </button>
            );
          })}
        </div>
        {data.missing.length > 0 && (
          <p role="alert" className="mt-3 text-sm text-alert-red">
            Para encenderlo falta: {data.missing.join(", ")}.
          </p>
        )}
        {data.failing_since && (
          <p role="alert" className="mt-3 text-sm text-alert-red">
            Con problemas desde {moment(data.failing_since)}: {data.last_failure}
          </p>
        )}
        {data.amazon_paused_until && (
          <p className="mt-3 text-sm">
            Amazon ha pedido bajar el ritmo: lo automático espera hasta las{" "}
            {moment(data.amazon_paused_until)}.
          </p>
        )}
      </section>

      <Figures data={data} />
      <Queue data={data} />
      <Filters data={data} />
      <Brands data={data} key={`${data.custom_brands}-${data.brands.length}`} />

      <AlertDialog open={confirming} onOpenChange={setConfirming}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>¿Poner en marcha la publicación automática?</AlertDialogTitle>
            <AlertDialogDescription>
              Publicará solo en el canal principal, la web y las redes, de {data.start_hour}:00 a{" "}
              {data.end_hour}:00 y cada 15, 30 o 60 minutos según los chollos buenos que haya.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancelar</AlertDialogCancel>
            <AlertDialogAction onClick={() => save.mutate("live")}>
              Poner en marcha
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}

function Figures({ data }: { readonly data: AutopilotStatus }) {
  const figures: [string, string][] = [
    ["Publicados hoy", String(data.published_today)],
    ["En cola", String(data.queue_size)],
    ["Ritmo actual", `${data.interval_minutes} min`],
    ["Llamadas a Amazon hoy", `${data.amazon_calls} de ${data.amazon_limit}`],
    ["Última publicación", moment(data.last_published_at)],
    ["Última búsqueda", moment(data.last_discovery_at)],
  ];
  if (data.mode === "test")
    figures.unshift(["Pruebas enviadas", `${data.test_sent} de ${data.test_limit}`]);
  return (
    <dl className="grid grid-cols-2 gap-2 md:grid-cols-3">
      {figures.map(([label, value]) => (
        <div key={label} className="bg-surface-800 border border-surface-700 p-3">
          <dt className="text-xs text-muted-foreground">{label}</dt>
          <dd className="mt-1 font-mono text-sm font-bold">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

function Queue({ data }: { readonly data: AutopilotStatus }) {
  return (
    <section className={sectionCls}>
      <h3 className={titleCls}>Próximos candidatos</h3>
      {data.queue.length === 0 ? (
        <p className="mt-3 text-sm text-muted-foreground">
          No hay ningún chollo que cumpla los filtros ahora mismo.
        </p>
      ) : (
        <ul className="mt-3 divide-y divide-surface-700">
          {data.queue.map((item) => (
            <li key={item.asin} className="py-2 sm:flex sm:items-baseline sm:gap-4">
              <div className="min-w-0 flex-1">
                <a
                  href={`https://www.amazon.es/dp/${item.asin}`}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="block break-words text-sm hover:text-cyan-glow"
                >
                  {item.title}
                </a>
                {RETURN_LABELS[item.origin] && (
                  <p className="mt-0.5 text-xs text-muted-foreground">
                    <span className="text-cyan-glow">{RETURN_LABELS[item.origin]}</span> · Última
                    publicación: {moment(item.last_published_at)}
                  </p>
                )}
              </div>
              <span className="whitespace-nowrap font-mono text-xs">
                {formatPrice(item.price)}{" "}
                <s className="text-muted-foreground">{formatPrice(item.previous_price)}</s> −
                {item.discount_pct} %
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function Filters({ data }: { readonly data: AutopilotStatus }) {
  const { seen, passed, filters } = data.filters;
  return (
    <section className={sectionCls}>
      <h3 className={titleCls}>Qué limita la cantidad</h3>
      <p className="mt-2 text-sm text-muted-foreground">
        En los últimos {data.filter_days} días ha visto {seen} productos y han pasado {passed}.
        Descuento admitido: del {data.min_discount} % ({data.min_discount_expensive} % desde{" "}
        {data.expensive_from} €) al {data.max_discount} %; precio mínimo,{" "}
        {formatPrice(data.min_price)}. A los tuyos que vuelven a estar en oferta les basta con el 10
        %, sin precio mínimo ni filtro de marcas.
        {data.similar_hours > 0 &&
          ` Como mucho uno de la misma marca y tipo de producto cada ${data.similar_hours} horas, contando los tuyos.`}
      </p>
      {filters.length > 0 && (
        <table className="mt-3 w-full text-sm">
          <thead>
            <tr className="text-left text-xs text-muted-foreground">
              <th className="py-1 font-normal">Filtro</th>
              <th className="py-1 pl-3 text-right font-normal">Descarta</th>
              <th className="py-1 pl-3 text-right font-normal">Único motivo</th>
            </tr>
          </thead>
          <tbody>
            {filters.map((filter) => (
              <tr key={filter.reason} className="border-t border-surface-700">
                <td className="py-1.5">{FILTER_LABELS[filter.reason] ?? filter.reason}</td>
                <td className="py-1.5 pl-3 text-right font-mono">{filter.total}</td>
                <td className="py-1.5 pl-3 text-right font-mono">{filter.only_this}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

function Brands({ data }: { readonly data: AutopilotStatus }) {
  const client = useQueryClient();
  const saved = data.brands.join("\n");
  const [text, setText] = useState(saved);
  const save = useMutation({
    mutationFn: autopilotApi.setBrands,
    onSuccess: (status) => {
      client.setQueryData(QUERY_KEY, status);
      setText(status.brands.join("\n"));
      toast.success("Marcas guardadas");
    },
    onError: (error) => toast.error(errorMessage(error, "No se pudieron guardar las marcas")),
  });
  const lines = text.split("\n").filter((line) => line.trim());

  return (
    <section className={sectionCls}>
      <h3 className={titleCls}>Marcas admitidas</h3>
      <p id="autopilot-brands-help" className="mt-2 text-sm text-muted-foreground">
        Una por línea. Con un asterisco al final (Sony*) la marca es destacada y sale antes. Los
        cambios se aplican en la siguiente búsqueda.
      </p>
      <textarea
        value={text}
        onChange={(event) => setText(event.target.value)}
        rows={10}
        aria-label="Marcas admitidas"
        aria-describedby="autopilot-brands-help"
        className={`${adminInputCls} mt-3`}
      />
      <div className="mt-3 flex flex-wrap gap-2">
        <button
          type="button"
          disabled={save.isPending || text === saved || lines.length === 0}
          onClick={() => save.mutate(lines)}
          className="bg-cyan-glow text-surface-900 px-4 py-2 font-mono text-xs font-bold disabled:opacity-50"
        >
          GUARDAR MARCAS
        </button>
        {data.custom_brands && (
          <button
            type="button"
            disabled={save.isPending}
            onClick={() => save.mutate(null)}
            className="border border-surface-600 px-4 py-2 font-mono text-xs disabled:opacity-50"
          >
            VOLVER A LA LISTA INICIAL
          </button>
        )}
      </div>
    </section>
  );
}
