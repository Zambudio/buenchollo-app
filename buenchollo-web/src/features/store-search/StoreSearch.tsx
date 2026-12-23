import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ExternalLink, Loader2, Search } from "lucide-react";
import { formatPrice, TIME_ZONE } from "@/lib/format";
import { ApiError } from "@/services/api/client";
import {
  storeSearchService,
  type AmazonOffer,
  type OtherOffer,
  type OtherStore,
  type StoreSearchResult,
  type StoreStatus,
} from "@/services/api/store-search";

/** Algo más que lo que el servidor espera a cada tienda (13 s). */
const TIMEOUT_MS = 20_000;

const CARD = "rounded-xl border border-surface-700 bg-surface-800";
const BUTTON =
  "inline-flex min-h-11 items-center justify-center gap-2 rounded-lg px-5 font-mono text-xs font-bold transition-colors";
const PRIMARY = `${BUTTON} bg-cyan-glow text-surface-900 hover:bg-foreground`;
const SECONDARY = `${BUTTON} border border-surface-700 text-muted-foreground hover:border-cyan-glow hover:text-cyan-glow`;

// Si el precio y el botón no caben juntos, el botón baja y ocupa todo el ancho.
const PRICE_AND_LINK =
  "flex flex-wrap items-center justify-between gap-x-4 gap-y-3 sm:shrink-0 sm:flex-nowrap";

const when = (iso: string) =>
  new Date(iso).toLocaleString("es-ES", {
    day: "numeric",
    month: "long",
    hour: "numeric",
    minute: "2-digit",
    timeZone: TIME_ZONE,
  });

function errorText(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 429)
      return "Has hecho muchas búsquedas en otras tiendas. Vuelve a intentarlo más tarde.";
    if (error.status === 400) return error.message;
  }
  return "No hemos podido consultar las otras tiendas.";
}

type State =
  | { step: "idle" }
  | { step: "loading" }
  | { step: "error"; message: string }
  | { step: "done"; result: StoreSearchResult };

interface Props {
  query: string;
  /** Título del bloque destacado, cuando no hay chollos que enseñar. Sin él, es una opción discreta. */
  highlight?: string;
  /** Ya se sabe si hay resultados propios. */
  ready: boolean;
}

/** «Buscar en otras tiendas» (ADR-032). Solo consulta al pulsar. Los datos de
 *  Amazon no se guardan en el navegador: su licencia no lo permite. */
export function StoreSearch({ query, highlight, ready }: Props) {
  const [state, setState] = useState<State>({ step: "idle" });
  const heading = useRef<HTMLHeadingElement>(null);
  const request = useRef<AbortController | null>(null);
  const { data } = useQuery({
    queryKey: ["store-search-status"],
    queryFn: storeSearchService.status,
    staleTime: 5 * 60_000,
    retry: false,
  });

  useEffect(() => () => request.current?.abort(), []);

  // El botón pulsado desaparece: sin esto, el foco del teclado se perdería.
  useEffect(() => {
    if (state.step === "loading") heading.current?.focus();
  }, [state.step]);

  const search = async () => {
    const controller = new AbortController();
    request.current = controller;
    const timer = setTimeout(() => controller.abort(), TIMEOUT_MS);
    setState({ step: "loading" });
    try {
      const result = await storeSearchService.search(query, controller.signal);
      setState({ step: "done", result });
    } catch (error) {
      setState({ step: "error", message: errorText(error) });
    } finally {
      clearTimeout(timer);
    }
  };

  if (state.step === "idle") {
    if (!data?.enabled || !ready) return null;
    if (!highlight) {
      return (
        <div className="mt-6 flex flex-col items-center gap-3 text-center text-sm text-muted-foreground sm:flex-row sm:justify-center">
          <span>¿No es lo que buscas?</span>
          <button type="button" onClick={search} className={SECONDARY}>
            <Search className="size-4" aria-hidden /> Buscar en otras tiendas
          </button>
        </div>
      );
    }
    return (
      <section className="rounded-xl border border-cyan-glow/50 bg-surface-800 px-5 py-8 text-center">
        <h2 className="text-xl font-bold tracking-tight">{highlight}</h2>
        <p className="mx-auto mt-2 mb-5 max-w-md text-sm text-muted-foreground">
          Podemos mirar a qué precio está ahora <strong className="break-words">{query}</strong> en
          Amazon y en otras tiendas.
        </p>
        <button type="button" onClick={search} className={PRIMARY}>
          <Search className="size-4" aria-hidden /> Buscar en otras tiendas
        </button>
      </section>
    );
  }

  return (
    <section className="mt-6">
      <h2
        ref={heading}
        tabIndex={-1}
        className="mb-4 text-xl font-bold tracking-tight break-words outline-none"
      >
        «{query}» en otras tiendas
      </h2>
      <div role="status" className={state.step === "loading" ? "" : "sr-only"}>
        {state.step === "loading" ? (
          <p
            className={`${CARD} flex items-center justify-center gap-3 px-5 py-10 text-sm text-muted-foreground`}
          >
            <Loader2 className="size-5 animate-spin text-cyan-glow motion-reduce:animate-none" />
            Consultando Amazon y otras tiendas…
          </p>
        ) : (
          state.step === "done" && "Búsqueda terminada."
        )}
      </div>
      {state.step === "error" && (
        <div className={`${CARD} px-5 py-8 text-center`}>
          <p role="alert" className="mb-4 text-sm">
            {state.message}
          </p>
          <button type="button" onClick={search} className={SECONDARY}>
            Volver a intentarlo
          </button>
        </div>
      )}
      {state.step === "done" && <Results result={state.result} />}
    </section>
  );
}

function Results({ result: { amazon, stores, offers } }: { result: StoreSearchResult }) {
  // Lo normal es que todo el catálogo tenga la misma hora: se dice una vez, al final.
  const hoursOf = (key: string) =>
    new Set(offers.filter((o) => o.store === key && o.updated_at).map((o) => o.updated_at));
  return (
    <div className="space-y-6">
      <section aria-label="Amazon" className={`${CARD} p-4 sm:p-5`}>
        <h3 className="mb-3 text-lg font-bold">Amazon</h3>
        {amazon.status === "ok" ? (
          <>
            <ul className="divide-y divide-surface-700">
              {amazon.offers.map((offer) => (
                <AmazonRow key={offer.url} offer={offer} />
              ))}
            </ul>
            <p className="mt-3 border-t border-surface-700 pt-3 text-xs text-muted-foreground">
              {amazon.checked_at && <>Precios consultados el {when(amazon.checked_at)}. </>}
              El precio y la disponibilidad pueden cambiar: vale el que veas en Amazon al comprar.
            </p>
          </>
        ) : (
          <Notice>{AMAZON_NOTICE[amazon.status]}</Notice>
        )}
      </section>

      {stores.length > 0 && (
        <section aria-label="Otras tiendas" className={`${CARD} p-4 sm:p-5`}>
          <h3 className="mb-3 text-lg font-bold">Otras tiendas</h3>
          {offers.length > 0 && (
            <ul className="mb-3 divide-y divide-surface-700 border-b border-surface-700">
              {offers.map((offer) => (
                <OtherRow key={offer.url} offer={offer} showHour={hoursOf(offer.store).size > 1} />
              ))}
            </ul>
          )}
          <div className="space-y-1">
            {offers.length > 0 && (
              <Notice>
                Primero lo más parecido a tu búsqueda y, después, por precio, con el envío incluido
                si la tienda lo indica.
              </Notice>
            )}
            {stores.map((store) => (
              <Notice key={store.key}>
                {storeNotice(store.name, store.status, [...hoursOf(store.key)])}
              </Notice>
            ))}
          </div>
        </section>
      )}

      <p className="text-xs text-muted-foreground">
        Los enlaces a las tiendas son de afiliado: si compras a través de ellos, podemos recibir una
        comisión sin coste adicional para ti. Estos precios no son chollos revisados por nosotros.
      </p>
    </div>
  );
}

const AMAZON_NOTICE: Record<Exclude<StoreStatus, "ok">, string> = {
  empty: "No hemos encontrado este producto en Amazon.",
  limit: "Hemos llegado al límite de consultas a Amazon por ahora. Vuelve a probar más tarde.",
  unavailable: "Amazon no responde en este momento. Vuelve a probar en unos minutos.",
};

function storeNotice(name: string, status: OtherStore["status"], hours: (string | null)[]): string {
  if (status === "empty") return `No hemos encontrado este producto en ${name}.`;
  if (status === "incomplete")
    return `Hay muchos artículos parecidos en ${name} y no hemos podido revisarlos todos. Prueba con una búsqueda más concreta.`;
  if (status === "ok" && hours.length === 1 && hours[0])
    return `Precios de ${name} del ${when(hours[0])}. Pueden haber cambiado desde entonces.`;
  if (status === "ok") return `Los precios de ${name} pueden haber cambiado.`;
  return `${name} no está disponible en este momento.`;
}

function Notice({ children }: { children: React.ReactNode }) {
  return <p className="text-xs text-muted-foreground">{children}</p>;
}

function AmazonRow({ offer }: { offer: AmazonOffer }) {
  return (
    <li className="flex flex-col gap-3 py-4 first:pt-0 sm:flex-row sm:items-center">
      <div className="flex min-w-0 flex-1 items-center gap-3">
        {offer.image_url && (
          <img
            src={offer.image_url}
            alt=""
            loading="lazy"
            referrerPolicy="no-referrer"
            className="size-16 shrink-0 rounded-lg bg-white object-contain p-1"
          />
        )}
        <p className="line-clamp-3 min-w-0 text-sm break-words">{offer.title}</p>
      </div>
      <div className={PRICE_AND_LINK}>
        <dl className="flex flex-wrap gap-x-4">
          {offer.new_price && (
            <Price
              label={offer.refurbished ? "Reacondicionado" : "Nuevo"}
              value={offer.new_price}
              strong
            />
          )}
          {offer.used_price && (
            <Price label="Usado" value={offer.used_price} strong={!offer.new_price} />
          )}
        </dl>
        <StoreLink store="amazon" name="Amazon" offer={offer} />
      </div>
    </li>
  );
}

function OtherRow({ offer, showHour }: { offer: OtherOffer; showHour: boolean }) {
  return (
    <li className="flex flex-col gap-3 py-4 first:pt-0 sm:flex-row sm:items-center">
      <div className="min-w-0 flex-1">
        <p className="font-mono text-xs text-cyan-glow">{offer.store_name}</p>
        <p className="line-clamp-3 text-sm break-words">{offer.title}</p>
        <p className="mt-1 flex flex-wrap gap-x-3 text-xs">
          {offer.in_stock === true && <span className="text-muted-foreground">Disponible</span>}
          {offer.in_stock === false && <span className="text-alert-red">Agotado</span>}
          {offer.refurbished && <span className="text-muted-foreground">Reacondicionado</span>}
          {showHour && offer.updated_at && (
            <span className="text-muted-foreground">Precio del {when(offer.updated_at)}</span>
          )}
        </p>
        {offer.unconfirmed && (
          <p className="mt-1 text-xs font-bold text-amber-800 dark:text-amber-300">
            Disponibilidad y envío por confirmar en la tienda
          </p>
        )}
      </div>
      <div className={PRICE_AND_LINK}>
        <div>
          <p className="text-lg font-bold whitespace-nowrap">{formatPrice(Number(offer.price))}</p>
          {!(offer.unconfirmed && offer.shipping == null) && (
            <p className="text-xs text-muted-foreground">{shippingText(offer.shipping)}</p>
          )}
        </div>
        <StoreLink store={offer.store} name={offer.store_name} offer={offer} />
      </div>
    </li>
  );
}

function shippingText(shipping: string | null | undefined): string {
  if (shipping == null) return "Envío no indicado";
  const cost = Number(shipping);
  return cost > 0 ? `+ ${formatPrice(cost)} de envío aparte` : "Envío gratis";
}

function Price({ label, value, strong }: { label: string; value: string; strong: boolean }) {
  return (
    <div>
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className={`whitespace-nowrap ${strong ? "text-lg font-bold" : "text-base"}`}>
        {formatPrice(Number(value))}
      </dd>
    </div>
  );
}

function StoreLink({
  store,
  name,
  offer,
}: {
  store: string;
  name: string;
  offer: { title: string; url: string; click_token: string };
}) {
  return (
    <a
      href={offer.url}
      target="_blank"
      rel="noopener noreferrer nofollow sponsored"
      onClick={() => storeSearchService.trackClick(store, offer)}
      aria-label={`Ver ${offer.title} en ${name}`}
      className="btn-cta inline-flex min-h-11 grow items-center justify-center gap-1.5 px-4 whitespace-nowrap sm:grow-0 text-sm transition-colors"
    >
      Ver en {name} <ExternalLink className="size-4" aria-hidden />
    </a>
  );
}
