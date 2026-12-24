import { logError } from "@/lib/logger";
import { createFileRoute, Link, notFound, useNavigate } from "@tanstack/react-router";
import { useEffect, useState } from "react";
import { dealsService, favoritesApi, type DealDetailData } from "@/services/api/deals";
import { Layout } from "@/components/layout/Layout";
import { DealCard, type DealCardData } from "@/features/deals/components/DealCard";
import { Comments } from "@/features/deals/components/Comments";
import { RecommendedAlertsBlock } from "@/features/alerts/components/RecommendedAlertsBlock";
import { ShareDialog } from "@/features/deals/components/ShareBox";
import { DealVoteControl } from "@/features/deals/components/DealVoteControl";
import { StoreAvailability } from "@/features/deals/components/StoreAvailability";
import { DealAuthor } from "@/features/deals/components/DealAuthor";
import { CouponCode } from "@/features/deals/components/CouponCode";
import {
  Carousel,
  CarouselContent,
  CarouselItem,
  type CarouselApi,
} from "@/components/ui/carousel";
import { useAuth } from "@/hooks/useAuth";
import {
  formatPrice,
  formatRelativeTime,
  calculateDiscount,
  TIME_ZONE,
  hasRecommendedPrice,
  RECOMMENDED_PRICE_LABEL,
} from "@/lib/format";
import {
  ExpiredCurrentPrice,
  OfferStatusNotice,
} from "@/features/deals/components/OfferStatusNotice";
import { errorMessage } from "@/lib/errors";
import {
  Heart,
  ExternalLink,
  MessageSquare,
  Share2,
  AlertCircle,
  ChevronLeft,
  ChevronRight,
  Maximize2,
  X,
  Pencil,
  Trash2,
} from "lucide-react";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { toast } from "sonner";
import ReactMarkdown from "react-markdown";
import { ApiError } from "@/services/api/client";
import { pageHead } from "@/lib/seo/head";
import { dealPageSeo } from "@/lib/seo/deal";

export const Route = createFileRoute("/chollo/$slug")({
  component: DealDetail,
  // Otra ficha, otro montaje: sin esto se heredan la foto, el voto y el favorito.
  remountDeps: ({ params }) => params,
  loader: async ({ params }) => {
    try {
      // `now` viaja con el HTML: la antigüedad del precio debe salir igual al hidratar.
      return { meta: await dealsService.getBySlug(params.slug), now: Date.now() };
    } catch (error) {
      // 404 real para buscadores; cualquier otro fallo (API caída) se propaga
      // como error 5xx para que el buscador reintente en vez de indexar vacío.
      if (error instanceof ApiError && error.status === 404) throw notFound();
      throw error;
    }
  },
  head: ({ loaderData }) => (loaderData?.meta ? pageHead(dealPageSeo(loaderData.meta)) : {}),
});

function DealDetail() {
  const { slug } = Route.useParams();
  const loaderData = Route.useLoaderData();
  const now = new Date(loaderData.now);
  const { user, isAdmin } = useAuth();
  const [deal, setDeal] = useState<DealDetailData | null>(
    (loaderData?.meta as DealDetailData | null) ?? null,
  );
  const [related, setRelated] = useState<DealCardData[]>([]);
  const [commentCount, setCommentCount] = useState(0);
  const [myVote, setMyVote] = useState<number>(0);
  const [votingLoading, setVotingLoading] = useState(false);
  const [fav, setFav] = useState(false);
  const [loading, setLoading] = useState(!loaderData?.meta);
  const [activeImg, setActiveImg] = useState(0);
  const [lightboxOpen, setLightboxOpen] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const navigate = useNavigate();

  const deleteDeal = async () => {
    if (!deal) return;
    setDeleting(true);
    try {
      await dealsService.delete(deal.id);
      toast.success("Chollo eliminado");
      navigate({ to: "/admin/chollos", search: { edit: undefined } });
    } catch (e: unknown) {
      toast.error(errorMessage(e));
      setDeleting(false);
    }
  };
  const [relatedApi, setRelatedApi] = useState<CarouselApi>();
  const [relatedCanPrev, setRelatedCanPrev] = useState(false);
  const [relatedCanNext, setRelatedCanNext] = useState(false);
  const [thumbApi, setThumbApi] = useState<CarouselApi>();
  const [thumbCanPrev, setThumbCanPrev] = useState(false);
  const [thumbCanNext, setThumbCanNext] = useState(false);

  useEffect(() => {
    if (!relatedApi) return;
    const onSelect = () => {
      setRelatedCanPrev(relatedApi.canScrollPrev());
      setRelatedCanNext(relatedApi.canScrollNext());
    };
    onSelect();
    relatedApi.on("select", onSelect);
    relatedApi.on("reInit", onSelect);
    return () => {
      relatedApi.off("select", onSelect);
    };
  }, [relatedApi]);

  useEffect(() => {
    if (!thumbApi) return;
    const onSelect = () => {
      setThumbCanPrev(thumbApi.canScrollPrev());
      setThumbCanNext(thumbApi.canScrollNext());
    };
    onSelect();
    thumbApi.on("select", onSelect);
    thumbApi.on("reInit", onSelect);
    return () => {
      thumbApi.off("select", onSelect);
    };
  }, [thumbApi]);

  useEffect(() => {
    thumbApi?.scrollTo(activeImg);
  }, [thumbApi, activeImg]);

  // Efecto 1: carga los datos públicos del deal (no necesita auth).
  // Si el loader del router ya trajo el deal para este slug (SSR), lo
  // reutiliza en vez de repetir el fetch; "relacionados" ya no bloquea
  // el pintado del deal principal.
  useEffect(() => {
    let cancelled = false;
    const loadDeal = async () => {
      const dealFromLoader = loaderData?.meta as DealDetailData | null | undefined;
      setLoading(!dealFromLoader);
      try {
        const data = dealFromLoader ?? (await dealsService.getBySlug(slug));
        if (cancelled) return;
        setDeal(data);
        setCommentCount(data.comment_count ?? 0);

        if (data.category_id) {
          dealsService
            .search({ category_id: data.category_id, limit: 13 })
            .then((rel) => {
              if (cancelled) return;
              setRelated(rel.filter((d) => d.id !== data.id).slice(0, 12));
            })
            .catch((error) => logError("Error cargando chollos relacionados", error));
        }
      } catch (error) {
        logError("Error cargando el detalle del chollo", error);
      } finally {
        if (!cancelled) setLoading(false);
      }
    };
    loadDeal();
    return () => {
      cancelled = true;
    };
  }, [slug, loaderData]);

  // Efecto 2: carga el estado del usuario (voto y favorito) — solo cuando deal y user están listos
  useEffect(() => {
    if (!user || !deal) return;
    let cancelled = false;
    const loadUserState = async () => {
      const [myVoteVal, isFav] = await Promise.all([
        dealsService.getMyVote(deal.id).catch(() => 0),
        favoritesApi.check(deal.id).catch(() => false),
      ]);
      if (cancelled) return;
      setMyVote(myVoteVal);
      setFav(isFav);
    };
    loadUserState();
    return () => {
      cancelled = true;
    };
    // Reaccionamos sólo a cambios de identidad de deal/user, no a sus
    // referencias completas (que cambian en cada render por setDeal/votes).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [deal?.id, user?.id]);

  const vote = async (v: number) => {
    if (!user) {
      toast.error("Inicia sesión para votar");
      return;
    }
    if (!deal || votingLoading) return;
    setVotingLoading(true);
    try {
      const result = await dealsService.vote(deal.id, v as 1 | -1);
      setMyVote(result.my_vote);
      setDeal((d) =>
        d
          ? {
              ...d,
              temperature: result.temperature,
              votes_up: result.votes_up,
              votes_down: result.votes_down,
            }
          : d,
      );
    } catch (e: unknown) {
      toast.error(errorMessage(e, "Error al votar"));
    } finally {
      setVotingLoading(false);
    }
  };

  const scrollToComments = () => {
    document.getElementById("comentarios")?.scrollIntoView({ behavior: "smooth" });
  };

  const toggleFav = async () => {
    if (!user) {
      toast.error("Inicia sesión para guardar");
      return;
    }
    if (!deal) return;
    try {
      const result = await favoritesApi.toggle(deal.id);
      setFav(result.is_favorited);
    } catch (e: unknown) {
      toast.error(errorMessage(e, "Error al guardar el favorito"));
    }
  };

  const trackClick = async () => {
    if (!deal) return;
    try {
      await dealsService.trackClick(deal.id);
    } catch {
      /* no crítico */
    }
  };

  if (loading)
    return (
      <Layout>
        <div className="max-w-7xl mx-auto p-8 font-mono text-sm">CARGANDO...</div>
      </Layout>
    );
  if (!deal)
    return (
      <Layout>
        <div className="max-w-7xl mx-auto p-8 text-center">
          <h1 className="text-2xl font-bold mb-2">Chollo no encontrado</h1>
          <Link to="/explorar" className="text-cyan-glow font-mono text-xs">
            EXPLORAR CHOLLOS
          </Link>
        </div>
      </Layout>
    );

  // Estados ocultos al público
  const isExpired = deal.status === "expired";
  const isDraft = deal.status === "draft";
  const isScheduled = deal.status === "scheduled";
  if ((isDraft || isScheduled) && !isAdmin) {
    return (
      <Layout>
        <div className="max-w-7xl mx-auto p-8 text-center">
          <h1 className="text-2xl font-bold mb-2">Este chollo no está disponible</h1>
          <Link to="/explorar" className="text-cyan-glow font-mono text-xs">
            EXPLORAR CHOLLOS
          </Link>
        </div>
      </Layout>
    );
  }

  const discount =
    deal.discount_percentage ?? calculateDiscount(deal.current_price, deal.previous_price);

  const fmtDateTime = (s: string) =>
    new Date(s).toLocaleString("es-ES", {
      timeZone: TIME_ZONE,
      day: "2-digit",
      month: "short",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });

  return (
    <Layout>
      <div className="max-w-6xl mx-auto px-4 sm:px-6 py-8">
        <nav
          aria-label="Ruta de navegación"
          className="breadcrumbs font-mono text-xs text-muted-foreground mb-4"
        >
          <ol className="flex flex-wrap gap-x-1 gap-y-1">
            <li>
              <Link to="/" className="hover:text-cyan-glow">
                INICIO
              </Link>{" "}
              /
            </li>
            <li>
              <Link to="/explorar" className="hover:text-cyan-glow">
                EXPLORAR
              </Link>
              {(deal.category || deal.subcategory) && " /"}
            </li>
            {deal.category && (
              <li>
                <Link
                  to="/categoria/$slug"
                  params={{ slug: deal.category.slug }}
                  className="hover:text-cyan-glow"
                >
                  {deal.category.name.toUpperCase()}
                </Link>
                {deal.subcategory && " /"}
              </li>
            )}
            {deal.subcategory && (
              <li aria-current="page">
                <Link
                  to="/explorar"
                  search={{ cat: deal.category?.slug, sub: deal.subcategory.slug }}
                  className="text-foreground hover:text-cyan-glow"
                >
                  {deal.subcategory.name.toUpperCase()}
                </Link>
              </li>
            )}
          </ol>
        </nav>

        {/* Avisos de estado */}
        {isExpired && (
          <OfferStatusNotice
            now={now}
            status={deal.status}
            offerEndReason={deal.offer_end_reason}
            currentPrice={deal.current_price}
            lastPriceCheckAt={deal.last_price_check_at}
            storeName={deal.store?.name}
          />
        )}
        {isDraft && isAdmin && (
          <div className="mb-4 bg-surface-700 border border-surface-600 text-foreground px-4 py-3 font-mono text-xs uppercase flex items-center gap-2">
            <AlertCircle className="size-4" /> Vista previa · Esta publicación está en BORRADOR y no
            es visible para el público.
          </div>
        )}
        {isScheduled && isAdmin && (
          <div className="mb-4 bg-amber-500/10 border border-amber-500/40 text-amber-400 px-4 py-3 font-mono text-xs uppercase flex items-center gap-2">
            <AlertCircle className="size-4" /> Programado · Se publicará automáticamente el{" "}
            {deal.scheduled_for ? fmtDateTime(deal.scheduled_for) : "—"}.
          </div>
        )}

        <div className="product-layout grid lg:grid-cols-2 gap-8">
          <div className="product-gallery">
            {(() => {
              const gallery: string[] = (
                deal.images && deal.images.length > 0
                  ? deal.images
                  : deal.image_url
                    ? [deal.image_url]
                    : []
              ).filter(Boolean);
              const current = gallery[activeImg] ?? gallery[0];
              const prev = () => setActiveImg((i) => Math.max(0, i - 1));
              const next = () => setActiveImg((i) => Math.min(gallery.length - 1, i + 1));
              return (
                <>
                  {/* Imagen principal con flechas y botón agrandar */}
                  <div className="relative bg-white border border-surface-700 rounded-xl aspect-[4/3] overflow-hidden flex items-center justify-center group/img">
                    {current && (
                      <img
                        src={current}
                        alt={deal.title}
                        width="600"
                        height="450"
                        loading="eager"
                        decoding="async"
                        className="w-full h-full object-contain p-4"
                      />
                    )}

                    {/* Flechas de navegación */}
                    {gallery.length > 1 && (
                      <>
                        <button
                          type="button"
                          onClick={prev}
                          disabled={activeImg === 0}
                          className="absolute left-2 top-1/2 -translate-y-1/2 bg-surface-900/80 border border-surface-600 p-1.5 hover:border-cyan-glow disabled:opacity-20 transition z-10"
                          aria-label="Foto anterior"
                        >
                          <ChevronLeft className="size-5" />
                        </button>
                        <button
                          type="button"
                          onClick={next}
                          disabled={activeImg === gallery.length - 1}
                          className="absolute right-2 top-1/2 -translate-y-1/2 bg-surface-900/80 border border-surface-600 p-1.5 hover:border-cyan-glow disabled:opacity-20 transition z-10"
                          aria-label="Foto siguiente"
                        >
                          <ChevronRight className="size-5" />
                        </button>
                      </>
                    )}

                    {/* Botón agrandar */}
                    <button
                      type="button"
                      onClick={() => setLightboxOpen(true)}
                      className="absolute bottom-2 right-2 bg-surface-900/90 border border-surface-600 px-2 py-1.5 flex items-center gap-1.5 font-mono text-[10px] uppercase hover:border-cyan-glow transition z-10"
                      aria-label="Ver imagen ampliada"
                    >
                      <Maximize2 className="size-3" /> Agrandar
                    </button>

                    {/* Contador */}
                    {gallery.length > 1 && (
                      <span className="absolute bottom-2 left-2 bg-surface-900/80 font-mono text-[10px] px-2 py-1 text-muted-foreground z-10">
                        {activeImg + 1} / {gallery.length}
                      </span>
                    )}
                  </div>

                  {/* Miniaturas */}
                  {gallery.length > 1 && (
                    <Carousel setApi={setThumbApi} opts={{ align: "start" }} className="mt-2 px-1">
                      <CarouselContent>
                        {gallery.map((src, i) => (
                          <CarouselItem
                            key={src + i}
                            className="basis-1/4 sm:basis-1/5 lg:basis-1/6"
                          >
                            <button
                              type="button"
                              onClick={() => setActiveImg(i)}
                              aria-label={`Ver foto ${i + 1}`}
                              className={`aspect-square w-full bg-white border rounded-lg overflow-hidden transition ${i === activeImg ? "border-cyan-glow" : "border-surface-700 hover:border-surface-500"}`}
                            >
                              <img
                                src={src}
                                alt=""
                                width="120"
                                height="120"
                                loading="lazy"
                                decoding="async"
                                className="w-full h-full object-contain p-1"
                              />
                            </button>
                          </CarouselItem>
                        ))}
                      </CarouselContent>
                      <button
                        type="button"
                        onClick={() => thumbApi?.scrollPrev()}
                        disabled={!thumbCanPrev}
                        aria-label="Miniaturas anteriores"
                        className="absolute -left-3 top-1/2 -translate-y-1/2 bg-surface-900/80 border border-surface-600 p-1 hover:border-cyan-glow disabled:opacity-20 transition z-10"
                      >
                        <ChevronLeft className="size-4" />
                      </button>
                      <button
                        type="button"
                        onClick={() => thumbApi?.scrollNext()}
                        disabled={!thumbCanNext}
                        aria-label="Miniaturas siguientes"
                        className="absolute -right-3 top-1/2 -translate-y-1/2 bg-surface-900/80 border border-surface-600 p-1 hover:border-cyan-glow disabled:opacity-20 transition z-10"
                      >
                        <ChevronRight className="size-4" />
                      </button>
                    </Carousel>
                  )}

                  {/* Gráfica Keepa — histórico de precios */}
                  {deal.show_keepa_chart && deal.external_id && (
                    <details className="product-price-history mt-3 border border-surface-700 bg-surface-900 p-3">
                      <summary className="font-mono text-sm text-slate-600 dark:text-[#C2C9D6] cursor-pointer">
                        Ver histórico de precios
                      </summary>
                      <img
                        src={`https://graph.keepa.com/pricehistory.png?asin=${deal.external_id}&domain=es`}
                        alt="Histórico de precios en Amazon"
                        width="600"
                        height="300"
                        className="w-full rounded-xl mt-3"
                        loading="lazy"
                        decoding="async"
                        referrerPolicy="no-referrer"
                      />
                    </details>
                  )}

                  {/* Lightbox — estilo Amazon */}
                  {lightboxOpen && (
                    <div
                      role="dialog"
                      aria-modal="true"
                      aria-label="Visor de imágenes"
                      className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-6"
                      onClick={() => setLightboxOpen(false)}
                      onKeyDown={(e) => e.key === "Escape" && setLightboxOpen(false)}
                    >
                      <div
                        role="document"
                        className="bg-surface-900 border border-surface-700 rounded-xl overflow-hidden flex w-full max-w-5xl h-[88vh] shadow-2xl"
                        onClick={(e) => e.stopPropagation()}
                      >
                        {/* Imagen principal */}
                        <div className="relative flex-1 flex items-center justify-center overflow-hidden border-r border-surface-700 bg-white">
                          <img
                            src={current}
                            alt={deal.title}
                            width="900"
                            height="675"
                            decoding="async"
                            className="w-full h-full object-contain p-8"
                          />
                          {gallery.length > 1 && (
                            <>
                              <button
                                type="button"
                                onClick={prev}
                                disabled={activeImg === 0}
                                aria-label="Foto anterior"
                                className="absolute left-3 top-1/2 -translate-y-1/2 bg-surface-900/90 border border-surface-600 p-2.5 hover:border-cyan-glow disabled:opacity-20 transition"
                              >
                                <ChevronLeft className="size-6" />
                              </button>
                              <button
                                type="button"
                                onClick={next}
                                disabled={activeImg === gallery.length - 1}
                                aria-label="Foto siguiente"
                                className="absolute right-3 top-1/2 -translate-y-1/2 bg-surface-900/90 border border-surface-600 p-2.5 hover:border-cyan-glow disabled:opacity-20 transition"
                              >
                                <ChevronRight className="size-6" />
                              </button>
                              <span className="absolute bottom-3 left-1/2 -translate-x-1/2 bg-surface-900/80 font-mono text-[10px] px-2 py-1 text-muted-foreground">
                                {activeImg + 1} / {gallery.length}
                              </span>
                            </>
                          )}
                        </div>

                        {/* Panel derecho: cerrar + miniaturas */}
                        <div className="w-36 shrink-0 flex flex-col bg-surface-900">
                          <div className="flex justify-end p-2 border-b border-surface-700">
                            <button
                              type="button"
                              onClick={() => setLightboxOpen(false)}
                              aria-label="Cerrar"
                              className="p-1.5 border border-surface-600 hover:border-alert-red hover:text-alert-red transition"
                            >
                              <X className="size-4" />
                            </button>
                          </div>
                          <div className="flex-1 overflow-y-auto p-2 grid grid-cols-2 gap-1.5 content-start">
                            {gallery.map((src, i) => (
                              <button
                                key={src + i}
                                type="button"
                                onClick={() => setActiveImg(i)}
                                aria-label={`Ver foto ${i + 1}`}
                                className={`aspect-square bg-white border rounded-lg overflow-hidden transition ${i === activeImg ? "border-cyan-glow ring-1 ring-cyan-glow/30" : "border-surface-700 hover:border-surface-500"}`}
                              >
                                <img
                                  src={src}
                                  alt=""
                                  width="80"
                                  height="80"
                                  loading="lazy"
                                  decoding="async"
                                  className="w-full h-full object-contain p-0.5"
                                />
                              </button>
                            ))}
                          </div>
                        </div>
                      </div>
                    </div>
                  )}
                </>
              );
            })()}
          </div>

          <div className="product-info">
            <div
              className={`product-summary bg-surface-800 border rounded-xl p-5 mb-5 ${isExpired ? "border-alert-red/30" : "border-surface-700"}`}
            >
              {/* «hace N min» puede avanzar entre el HTML del servidor y la hidratación. */}
              <div className="posted-date mb-3 font-mono" suppressHydrationWarning>
                Publicado {formatRelativeTime(deal.published_at)}
              </div>
              <h1
                className={`product-title text-2xl sm:text-3xl lg:text-4xl tracking-tight mb-3 ${isExpired ? "text-muted-foreground" : ""}`}
              >
                {deal.title}
              </h1>
              {deal.short_description && (
                <p className="product-description text-muted-foreground mb-5">
                  {deal.short_description}
                </p>
              )}

              {/* Sin oferta: el último precio comprobado, rotulado como actual; nunca
                  el precio de la oferta tachado como si siguiera vigente. */}
              {isExpired && (
                <ExpiredCurrentPrice
                  now={now}
                  currentPrice={deal.current_price}
                  lastPriceCheckAt={deal.last_price_check_at}
                  storeName={deal.store?.name}
                />
              )}
              {!isExpired && (
                <>
                  <div
                    className={`product-price-block flex items-end gap-3 mb-3${hasRecommendedPrice(deal) ? " flex-wrap" : ""}`}
                  >
                    <span className="product-price font-mono tabular-nums leading-none">
                      {formatPrice(deal.current_price)}
                    </span>
                    {deal.previous_price && (
                      <>
                        <span className="previous-price font-mono pb-1">
                          {hasRecommendedPrice(deal) && (
                            <span className="rrp-label">{RECOMMENDED_PRICE_LABEL}</span>
                          )}
                          {formatPrice(deal.previous_price)}
                        </span>
                        {discount && (
                          <span className="badge-discount font-mono mb-1">-{discount}%</span>
                        )}
                      </>
                    )}
                  </div>
                  <OfferStatusNotice
                    now={now}
                    status={deal.status}
                    offerEndReason={deal.offer_end_reason}
                    currentPrice={deal.current_price}
                    lastPriceCheckAt={deal.last_price_check_at}
                    storeName={deal.store?.name}
                    className="product-price-freshness"
                  />
                </>
              )}
              {deal.store && (
                <div className="product-availability">
                  <StoreAvailability store={deal.store} />
                </div>
              )}
              {deal.shipping_info && (
                <p className="product-availability meta font-mono mb-3">📦 {deal.shipping_info}</p>
              )}

              {deal.author && (
                <div className="mb-4">
                  <DealAuthor author={deal.author} size="md" />
                </div>
              )}

              {/* Fecha de fin de oferta destacada */}
              {deal.expires_at && !isExpired && (
                <div className="product-countdown countdown mb-4 px-3 py-2 font-mono text-sm">
                  <span className="uppercase">⏱ Termina:</span>{" "}
                  <span>{fmtDateTime(deal.expires_at)}</span>
                </div>
              )}

              {!isExpired && <CouponCode code={deal.coupon_code} />}

              <a
                href={deal.affiliate_url ?? undefined}
                target="_blank"
                rel="noopener noreferrer nofollow sponsored"
                aria-label={`Ver oferta de ${deal.title} en ${deal.store?.name ?? "la tienda"}`}
                onClick={trackClick}
                className={`product-cta w-full inline-flex items-center justify-center gap-2 font-mono text-sm py-4 transition-colors ${
                  isExpired
                    ? "bg-surface-700 text-muted-foreground border border-alert-red/30 hover:bg-surface-600"
                    : "btn-cta"
                }`}
              >
                {isExpired ? (
                  <>
                    Ver precio actual en la tienda <ExternalLink className="size-4" />
                  </>
                ) : (
                  <>
                    Ir a la oferta <ExternalLink className="size-4" />
                  </>
                )}
              </a>

              <div className="product-social-row mt-4 border-t border-surface-700 pt-4">
                <DealVoteControl
                  temperature={deal.temperature}
                  myVote={myVote}
                  disabled={votingLoading}
                  size="detail"
                  onVote={vote}
                />
                <div className="social-actions">
                  <button
                    type="button"
                    onClick={toggleFav}
                    aria-label={fav ? "Quitar de favoritos" : "Guardar en favoritos"}
                    className={fav ? "is-active" : ""}
                  >
                    <Heart className={fav ? "fill-current" : ""} />
                  </button>
                  <button
                    type="button"
                    onClick={scrollToComments}
                    aria-label="Ver comentarios"
                    className="social-count"
                  >
                    <MessageSquare /> {commentCount}
                  </button>
                  <ShareDialog
                    url={`/chollo/${deal.slug}`}
                    title={deal.title}
                    price={deal.current_price}
                    trigger={
                      <button type="button" aria-label="Compartir">
                        <Share2 />
                      </button>
                    }
                  />
                </div>
              </div>
            </div>

            {isAdmin && (
              <div className="product-admin-actions flex flex-wrap gap-2 mb-5">
                <Link
                  to="/admin/chollos"
                  search={{ edit: deal.id }}
                  className="flex items-center gap-2 border border-amber-500/50 text-amber-400 px-3 py-2 font-mono text-xs hover:border-amber-400 hover:bg-amber-400/10 transition-colors"
                >
                  <Pencil className="size-4" /> EDITAR
                </Link>
                <AlertDialog>
                  <AlertDialogTrigger asChild>
                    <button
                      type="button"
                      disabled={deleting}
                      className="flex items-center gap-2 border border-alert-red/50 text-alert-red px-3 py-2 font-mono text-xs hover:border-alert-red hover:bg-alert-red/10 transition-colors disabled:opacity-50"
                    >
                      <Trash2 className="size-4" /> {deleting ? "ELIMINANDO…" : "ELIMINAR"}
                    </button>
                  </AlertDialogTrigger>
                  <AlertDialogContent>
                    <AlertDialogHeader>
                      <AlertDialogTitle>Eliminar chollo</AlertDialogTitle>
                      <AlertDialogDescription>
                        ¿Eliminar «{deal.title}»? Se borrarán también sus votos, comentarios,
                        favoritos y publicaciones programadas. No se puede deshacer.
                      </AlertDialogDescription>
                    </AlertDialogHeader>
                    <AlertDialogFooter>
                      <AlertDialogCancel>Cancelar</AlertDialogCancel>
                      <AlertDialogAction onClick={deleteDeal}>Eliminar</AlertDialogAction>
                    </AlertDialogFooter>
                  </AlertDialogContent>
                </AlertDialog>
              </div>
            )}

            {deal.description && (
              <div className="product-description mt-6 bg-surface-800 border border-surface-700 p-5">
                <h2 className="font-mono text-xs uppercase text-cyan-glow mb-4">Descripción</h2>
                <div className="prose dark:prose-invert prose-sm max-w-none prose-p:leading-relaxed prose-p:text-foreground/90 prose-li:text-foreground/90">
                  <ReactMarkdown>{deal.description}</ReactMarkdown>
                </div>
              </div>
            )}
          </div>
        </div>

        {related.length > 0 && (
          <section className="mt-8">
            <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 mb-4 border-b border-surface-700 pb-3">
              <div className="flex items-center gap-3">
                <div className="size-2 bg-cyan-glow rounded-full animate-pulse" />
                <h2 className="text-foreground font-bold text-lg tracking-tight font-mono">
                  CHOLLOS RELACIONADOS
                </h2>
              </div>
              {deal.category && (
                <Link
                  to="/categoria/$slug"
                  params={{ slug: deal.category.slug }}
                  className="font-mono text-xs text-cyan-glow hover:text-foreground shrink-0"
                >
                  VER MÁS DE {deal.category.name.toUpperCase()}
                </Link>
              )}
            </div>

            <Carousel setApi={setRelatedApi} opts={{ align: "start" }} className="px-1">
              <CarouselContent>
                {related.map((d) => (
                  <CarouselItem key={d.id} className="basis-[85%] sm:basis-1/2 lg:basis-1/4">
                    <DealCard deal={d} />
                  </CarouselItem>
                ))}
              </CarouselContent>
              <button
                type="button"
                onClick={() => relatedApi?.scrollPrev()}
                disabled={!relatedCanPrev}
                aria-label="Anteriores"
                className="absolute -left-3 top-1/2 -translate-y-1/2 bg-surface-900/80 border border-surface-600 p-1.5 hover:border-cyan-glow disabled:opacity-20 transition z-10"
              >
                <ChevronLeft className="size-5" />
              </button>
              <button
                type="button"
                onClick={() => relatedApi?.scrollNext()}
                disabled={!relatedCanNext}
                aria-label="Siguientes"
                className="absolute -right-3 top-1/2 -translate-y-1/2 bg-surface-900/80 border border-surface-600 p-1.5 hover:border-cyan-glow disabled:opacity-20 transition z-10"
              >
                <ChevronRight className="size-5" />
              </button>
            </Carousel>
          </section>
        )}

        {/* Alertas recomendadas contextuales */}
        <RecommendedAlertsBlock deal={deal} />

        <div id="comentarios" className="scroll-mt-20">
          <Comments
            dealId={deal.id}
            onCountChange={async () => {
              try {
                const fresh = await dealsService.getBySlug(deal.slug);
                setCommentCount(fresh.comment_count ?? 0);
              } catch {
                /* no crítico */
              }
            }}
          />
        </div>
      </div>
    </Layout>
  );
}
