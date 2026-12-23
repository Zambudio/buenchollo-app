import { useEffect, useRef, useState } from "react";
import { Link } from "@tanstack/react-router";
import { ChevronLeft, ChevronRight, Pause, Play } from "lucide-react";
import {
  Carousel,
  CarouselContent,
  CarouselItem,
  type CarouselApi,
} from "@/components/ui/carousel";
import { cn } from "@/lib/utils";
import type { BlogPostCard } from "@/services/api/blog";

const ROTATION_MS = 7000;
const REDUCED_MOTION = "(prefers-reduced-motion: reduce)";

// Con movimiento reducido el cambio de artículo es instantáneo.
const CAROUSEL_OPTIONS = { loop: true, breakpoints: { [REDUCED_MOTION]: { duration: 0 } } };

const CONTROL_CLASS =
  "grid size-10 place-items-center rounded border border-surface-700 text-muted-foreground transition-colors hover:border-cyan-glow hover:text-cyan-glow focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cyan-glow";

function FeaturedCard({
  post,
  priority = false,
  showImage = true,
}: {
  post: BlogPostCard;
  priority?: boolean;
  showImage?: boolean;
}) {
  return (
    <Link
      to="/blog/$slug"
      params={{ slug: post.slug }}
      className="grid h-full grid-rows-[auto_1fr] overflow-hidden rounded-lg border border-cyan-glow/50 bg-surface-800/40 transition-colors hover:border-cyan-glow focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-cyan-glow md:grid-cols-2 md:grid-rows-1"
    >
      {/* Alto propio: la tarjeta mide lo mismo antes y después de cargar la imagen. */}
      <div className="relative h-56 bg-surface-900 md:h-auto md:min-h-76">
        {showImage && post.cover_image_url && (
          <img
            src={post.cover_image_url}
            alt={post.cover_image_alt ?? ""}
            loading="eager"
            fetchPriority={priority ? "high" : undefined}
            className="absolute inset-0 size-full object-cover"
          />
        )}
      </div>
      <div className="flex flex-col justify-center p-6">
        <span className="mb-2 font-mono text-[10px] uppercase text-cyan-glow">
          Destacado{post.category ? ` · ${post.category.name}` : ""}
        </span>
        <h2 className="mb-2 text-2xl font-bold">{post.title}</h2>
        {post.excerpt && <p className="line-clamp-3 text-muted-foreground">{post.excerpt}</p>}
      </div>
    </Link>
  );
}

/** Artículos destacados de la portada del blog. Los elige y ordena la API. */
export function FeaturedCarousel({ posts }: { posts: BlogPostCard[] }) {
  const [first, second] = posts;
  if (!first) return null;
  return (
    <div className="mb-10">
      {!second ? <FeaturedCard post={first} priority /> : <RotatingCards posts={posts} />}
    </div>
  );
}

function RotatingCards({ posts }: { posts: BlogPostCard[] }) {
  const [api, setApi] = useState<CarouselApi>();
  const [selected, setSelected] = useState(0);
  const [stopped, setStopped] = useState(false);
  const [hovered, setHovered] = useState(false);
  const [focused, setFocused] = useState(false);
  const [dragging, setDragging] = useState(false);
  // Hasta saber la preferencia de movimiento no se mueve nada.
  const [reducedMotion, setReducedMotion] = useState(true);
  // Las portadas ocultas se piden tras cargar la página, de una en una. `loading="lazy"`
  // no basta: el navegador las da por cercanas y las pide todas a la vez que la principal.
  const [pageLoaded, setPageLoaded] = useState(false);
  const [furthest, setFurthest] = useState(0);
  const [used, setUsed] = useState(false);
  const regionRef = useRef<HTMLDivElement>(null);
  // El artículo que se va queda `inert`: si tenía el foco, pasa al que llega.
  const moveFocus = useRef(false);

  useEffect(() => {
    const query = window.matchMedia(REDUCED_MOTION);
    const update = () => setReducedMotion(query.matches);
    update();
    query.addEventListener("change", update);
    return () => query.removeEventListener("change", update);
  }, []);

  useEffect(() => {
    if (document.readyState === "complete") {
      setPageLoaded(true);
      return;
    }
    const onLoad = () => setPageLoaded(true);
    window.addEventListener("load", onLoad, { once: true });
    return () => window.removeEventListener("load", onLoad);
  }, []);

  useEffect(() => {
    if (!api) return;
    const onSelect = () => {
      moveFocus.current = api.rootNode().contains(document.activeElement);
      setSelected(api.selectedScrollSnap());
      setFurthest((value) => Math.max(value, api.selectedScrollSnap()));
    };
    const onPointerDown = () => setDragging(true);
    const onPointerUp = () => setDragging(false);
    onSelect();
    api.on("select", onSelect).on("reInit", onSelect);
    api.on("pointerDown", onPointerDown).on("pointerUp", onPointerUp);
    return () => {
      api.off("select", onSelect).off("reInit", onSelect);
      api.off("pointerDown", onPointerDown).off("pointerUp", onPointerUp);
    };
  }, [api]);

  const rotating = !(stopped || hovered || focused || dragging || reducedMotion);

  // `selected` entre las dependencias: tras un cambio a mano, el tiempo empieza de cero.
  useEffect(() => {
    if (!api || !rotating) return;
    const timer = window.setInterval(() => {
      if (!document.hidden) api.scrollNext();
    }, ROTATION_MS);
    return () => window.clearInterval(timer);
  }, [api, rotating, selected]);

  useEffect(() => {
    if (!moveFocus.current) return;
    moveFocus.current = false;
    regionRef.current
      ?.querySelector<HTMLElement>("[data-slide]:not([inert]) a")
      ?.focus({ preventScroll: true });
  }, [selected]);

  return (
    <Carousel
      ref={regionRef}
      setApi={setApi}
      opts={CAROUSEL_OPTIONS}
      aria-label="Artículos destacados"
      aria-roledescription="carrusel"
      onPointerEnter={(event) => {
        setUsed(true);
        setHovered(event.pointerType === "mouse");
      }}
      onPointerLeave={() => setHovered(false)}
      onFocus={(event) => {
        setUsed(true);
        setFocused(event.target.matches(":focus-visible"));
      }}
      onBlur={() => setFocused(false)}
    >
      <CarouselContent
        className="touch-pan-y touch-pinch-zoom"
        aria-live={rotating ? "off" : "polite"}
      >
        {posts.map((post, index) => (
          <CarouselItem
            key={post.id}
            data-slide
            aria-roledescription="diapositiva"
            aria-label={`${index + 1} de ${posts.length}`}
            inert={index !== selected}
          >
            <FeaturedCard
              post={post}
              priority={index === 0}
              showImage={index === 0 || used || (pageLoaded && index <= furthest + 1)}
            />
          </CarouselItem>
        ))}
      </CarouselContent>

      <div className="mt-3 flex items-center justify-center gap-2">
        <button
          type="button"
          aria-label="Artículo destacado anterior"
          onClick={() => api?.scrollPrev()}
          className={CONTROL_CLASS}
        >
          <ChevronLeft className="size-4" />
        </button>
        {posts.map((post, index) => (
          <button
            key={post.id}
            type="button"
            aria-label={`Ir al artículo ${index + 1} de ${posts.length}: ${post.title}`}
            aria-current={index === selected ? "true" : undefined}
            onClick={() => api?.scrollTo(index)}
            className="group grid size-8 place-items-center rounded focus-visible:outline-2 focus-visible:outline-cyan-glow"
          >
            <span
              className={cn(
                "h-2 rounded-full transition-all motion-reduce:transition-none",
                index === selected
                  ? "w-6 bg-cyan-glow"
                  : "w-2 bg-muted-foreground/60 group-hover:bg-cyan-glow",
              )}
            />
          </button>
        ))}
        <button
          type="button"
          aria-label="Artículo destacado siguiente"
          onClick={() => api?.scrollNext()}
          className={CONTROL_CLASS}
        >
          <ChevronRight className="size-4" />
        </button>
        <button
          type="button"
          aria-label={stopped ? "Reanudar el paso automático" : "Detener el paso automático"}
          onClick={() => setStopped((value) => !value)}
          className={cn(CONTROL_CLASS, "motion-reduce:hidden")}
        >
          {stopped ? <Play className="size-4" /> : <Pause className="size-4" />}
        </button>
      </div>
    </Carousel>
  );
}
