import { act, fireEvent, render, screen } from "@testing-library/react";
import { hydrateRoot } from "react-dom/client";
import { renderToString } from "react-dom/server";
import { beforeAll, describe, expect, it, vi } from "vitest";
import type { BlogPostCard } from "@/services/api/blog";
import { FeaturedCarousel } from "./FeaturedCarousel";

vi.mock("@tanstack/react-router", () => ({
  Link: ({
    children,
    params,
    ...props
  }: React.ComponentProps<"a"> & { to: string; params: { slug: string } }) => (
    <a {...props} href={`/blog/${params.slug}`}>
      {children}
    </a>
  ),
}));

function post(n: number): BlogPostCard {
  return {
    id: `p${n}`,
    title: `Artículo ${n}`,
    slug: `articulo-${n}`,
    excerpt: `Resumen ${n}`,
    cover_image_url: `https://cdn.example.com/${n}.webp`,
    cover_image_alt: `Portada ${n}`,
    tags: [],
    is_featured: true,
    published_at: "2026-12-01T20:00:00Z",
    reading_time_minutes: 5,
    category: null,
  };
}

/** Lo que manda el servidor, antes de que corra ningún script. */
function serverHtml(count: number): HTMLElement {
  const root = document.createElement("div");
  root.innerHTML = renderToString(
    <FeaturedCarousel posts={Array.from({ length: count }, (_, i) => post(i + 1))} />,
  );
  return root;
}

describe("FeaturedCarousel", () => {
  // Lo que Embla necesita del navegador y jsdom no trae.
  beforeAll(() => {
    const observer = vi.fn(function () {
      return { observe: vi.fn(), unobserve: vi.fn(), disconnect: vi.fn() };
    });
    vi.stubGlobal("IntersectionObserver", observer);
    vi.stubGlobal("ResizeObserver", observer);
    vi.stubGlobal(
      "matchMedia",
      vi.fn(() => ({ matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() })),
    );
    return () => vi.unstubAllGlobals();
  });

  it("sin artículos no pinta nada", () => {
    const { container } = render(<FeaturedCarousel posts={[]} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("con uno solo enseña la tarjeta sin controles", () => {
    render(<FeaturedCarousel posts={[post(1)]} />);
    expect(screen.getByRole("link", { name: /Artículo 1/ })).toHaveAttribute(
      "href",
      "/blog/articulo-1",
    );
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  it("el HTML del servidor trae los cuatro artículos y sus controles", () => {
    const html = serverHtml(4);
    expect([...html.querySelectorAll("a")].map((a) => a.getAttribute("href"))).toEqual([
      "/blog/articulo-1",
      "/blog/articulo-2",
      "/blog/articulo-3",
      "/blog/articulo-4",
    ]);
    expect(html.querySelectorAll("button[aria-label^='Ir al artículo']")).toHaveLength(4);
  });

  it("al principio solo se pide la primera imagen, con prioridad", () => {
    const images = [...serverHtml(4).querySelectorAll("img")];
    expect(images.map((img) => img.getAttribute("src"))).toEqual([
      "https://cdn.example.com/1.webp",
    ]);
    expect(images[0]).toHaveAttribute("loading", "eager");
    expect(images[0]).toHaveAttribute("fetchpriority", "high");
  });

  it("al acabar de cargar la página se pide la del siguiente, y las demás al usar el carrusel", () => {
    const { container } = render(<FeaturedCarousel posts={[1, 2, 3, 4].map(post)} />);
    expect(container.querySelectorAll("img")).toHaveLength(2);

    fireEvent.focus(screen.getByRole("button", { name: "Artículo destacado siguiente" }));
    expect(container.querySelectorAll("img")).toHaveLength(4);
  });

  it("el navegador hidrata el HTML del servidor sin diferencias", async () => {
    const root = serverHtml(4);
    const onRecoverableError = vi.fn();
    await act(async () => {
      hydrateRoot(root, <FeaturedCarousel posts={[1, 2, 3, 4].map(post)} />, {
        onRecoverableError,
      });
    });
    expect(onRecoverableError).not.toHaveBeenCalled();
  });

  it("los artículos que no se ven no reciben el foco ni se leen", () => {
    const slides = [...serverHtml(3).querySelectorAll("[aria-roledescription='diapositiva']")];
    expect(slides.map((slide) => slide.hasAttribute("inert"))).toEqual([false, true, true]);
  });
});
