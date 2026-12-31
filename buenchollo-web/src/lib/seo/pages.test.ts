import { describe, expect, it } from "vitest";
import type { BlogPostDetail } from "@/services/api/blog";
import { blogListSeo, blogPostPath, blogPostSeo } from "./blog";
import { categoriesIndexSeo, categoryIntro, categoryPageSeo } from "./category";
import { HOME_H1, homeSeo } from "./home";
import { faqSchema, organizationSchema, websiteSchema } from "./schema";
import { SITE_FAQ } from "./site-content";

/** Nodo JSON-LD como objeto plano para inspeccionarlo en los asserts. */
const plain = (value: unknown) => JSON.parse(JSON.stringify(value));

const types = (nodes: object[] | undefined) =>
  (nodes ?? []).map((node) => (node as { "@type": string })["@type"]);

describe("homeSeo", () => {
  const deals = [{ slug: "a", title: "A" }];

  it("primera página: canonical raíz, organización, web, lista y FAQ", () => {
    const seo = homeSeo({ page: 1, deals });
    expect(seo.path).toBe("/");
    expect(seo.title).toContain("Chollos de tecnología hoy");
    expect(types(seo.jsonLd)).toEqual(["Organization", "WebSite", "ItemList"]);
    expect(HOME_H1).toContain("Chollos de tecnología");
  });

  it("páginas siguientes: canonical propio y sin FAQ", () => {
    const seo = homeSeo({ page: 3, deals: [] });
    expect(seo.path).toBe("/?page=3");
    expect(seo.title).toContain("página 3");
    expect(types(seo.jsonLd)).toEqual(["Organization", "WebSite"]);
  });
});

describe("categoryPageSeo", () => {
  const audio = { slug: "audio", name: "Audio" };

  it("subcategoría con chollos: título con el número de ofertas, lista dentro de la colección y migas", () => {
    const seo = categoryPageSeo({
      slug: "auriculares",
      name: "Auriculares",
      parent: audio,
      intro: "Intro propia.",
      activeCount: 12,
      catalogCount: 12,
      maxDiscount: 64,
      image: "https://img/a.jpg",
      deals: [{ slug: "a", title: "A" }],
    });
    expect(seo.title).toBe("Chollos de Auriculares: 12 ofertas hoy | BuenChollo Tech");
    expect(seo.description).toBe(
      "12 ofertas de Auriculares activas hoy, hasta −64 %. Intro propia.",
    );
    expect(seo.path).toBe("/categoria/auriculares");
    expect(seo.image).toBe("https://img/a.jpg");
    expect(seo.noindex).toBe(false);
    expect(types(seo.jsonLd)).toEqual(["CollectionPage", "BreadcrumbList"]);
    const page = plain(seo.jsonLd![0]);
    expect(page.mainEntity["@type"]).toBe("ItemList");
    expect(page.mainEntity.itemListElement[0].url).toBe("https://buenchollotech.com/chollo/a");
    const crumbs = plain(seo.jsonLd![1]).itemListElement;
    expect(crumbs.map((c: { name: string }) => c.name)).toEqual([
      "Inicio",
      "Categorías",
      "Audio",
      "Auriculares",
    ]);
  });

  it("una sola oferta en singular", () => {
    const seo = categoryPageSeo({ ...audio, activeCount: 1, catalogCount: 1, deals: [] });
    expect(seo.title).toContain("1 oferta hoy");
  });

  it("sin ningún producto: fuera del índice y sin ItemList", () => {
    const seo = categoryPageSeo({
      slug: "energia",
      name: "Energía",
      activeCount: 0,
      catalogCount: 0,
      deals: [],
    });
    expect(seo.noindex).toBe(true);
    expect(seo.title).toBe("Chollos de Energía: ofertas y descuentos | BuenChollo Tech");
    expect(seo.description).toMatch(
      /^Ofertas de Energía: Chollos y ofertas de Energía de tecnología/,
    );
    expect(plain(seo.jsonLd![0]).mainEntity).toBeUndefined();
  });

  it("solo con productos sin oferta: indexable y sin anunciar ofertas de hoy", () => {
    const seo = categoryPageSeo({ ...audio, activeCount: 0, catalogCount: 3, deals: [] });
    expect(seo.noindex).toBe(false);
    expect(seo.title).not.toContain("hoy");
  });

  it("a partir de la página 2, canonical y título propios", () => {
    const seo = categoryPageSeo({
      ...audio,
      activeCount: 2,
      catalogCount: 90,
      page: 2,
      deals: [],
    });
    expect(seo.path).toBe("/categoria/audio?page=2");
    expect(seo.title).toContain("página 2");
  });

  it("la meta description nunca pasa de 158 caracteres", () => {
    const seo = categoryPageSeo({
      ...audio,
      intro: "palabra ".repeat(60),
      activeCount: 3,
      catalogCount: 3,
      deals: [],
    });
    expect(seo.description.length).toBeLessThanOrEqual(158);
  });

  it("intro de la API y, si falta, plantilla", () => {
    expect(categoryIntro("Audio", "  Texto propio ")).toBe("Texto propio");
    expect(categoryIntro("Tablets", null, true)).toMatch(
      /^Chollos y ofertas de Tablets seleccionados/,
    );
    expect(categoryIntro("Varios", "")).toContain("de tecnología");
  });
});

describe("categoriesIndexSeo", () => {
  it("título con el total, colección con la lista de categorías y migas", () => {
    const seo = categoriesIndexSeo(
      [
        { name: "Audio", slug: "audio" },
        { name: "Redes", slug: "redes" },
      ],
      40,
    );
    expect(seo.title).toBe("Categorías de chollos de tecnología: 40 ofertas hoy | BuenChollo Tech");
    expect(seo.description).toBe(
      "40 ofertas activas hoy en 2 categorías: audio, redes y más, con sus subcategorías.",
    );
    const list = plain(seo.jsonLd![0]).mainEntity;
    expect(list.itemListElement.map((i: { url: string }) => i.url)).toEqual([
      "https://buenchollotech.com/categoria/audio",
      "https://buenchollotech.com/categoria/redes",
    ]);
    expect(types(seo.jsonLd)).toEqual(["CollectionPage", "BreadcrumbList"]);
  });
});

function post(overrides: Partial<BlogPostDetail> = {}): BlogPostDetail {
  return {
    id: "p1",
    slug: "mejores-auriculares",
    title: "Los mejores auriculares",
    excerpt: "Guía de compra",
    cover_image_url: "https://img/cover.webp",
    published_at: "2026-11-01T00:00:00Z",
    updated_at: "2026-11-02T00:00:00Z",
    tags: ["audio"],
    category: { id: "c", name: "Guías", slug: "guias" },
    author: { display_name: "Pedro" },
    seo_title: null,
    seo_description: null,
    canonical_url: null,
    og_image_url: null,
    reading_time_minutes: 5,
    word_count: 900,
    ...overrides,
  } as BlogPostDetail;
}

describe("blogPostSeo", () => {
  it("artículo completo: BlogPosting con autor y metas de artículo", () => {
    const seo = blogPostSeo(post());
    expect(seo.path).toBe("/blog/mejores-auriculares");
    expect(seo.type).toBe("article");
    expect(types(seo.jsonLd)).toEqual(["BlogPosting", "BreadcrumbList"]);
    const article = plain(seo.jsonLd![0]);
    expect(article.author).toEqual({ "@type": "Person", name: "Pedro" });
    expect(article.timeRequired).toBe("PT5M");
    expect(seo.extraMeta).toContainEqual({ property: "article:tag", content: "audio" });
    expect(seo.extraMeta).toContainEqual({ property: "article:section", content: "Guías" });
  });

  it.each([
    ["sin ediciones", "2026-12-18T20:00:01.003Z", "2026-12-18T20:00:01.498Z"],
    ["editado", "2026-12-23T09:06:51.000Z", "2026-12-23T09:06:51.000Z"],
  ])("fecha de modificación coherente con la que se ve: %s", (_, updated_at, modified) => {
    const seo = blogPostSeo(post({ published_at: "2026-12-18T20:00:01.498Z", updated_at }));
    expect(plain(seo.jsonLd![0]).dateModified).toBe(modified);
    expect(seo.extraMeta).toContainEqual({ property: "article:modified_time", content: modified });
  });

  it("un canonical que es solo un slug se ignora y se usa la URL del artículo", () => {
    expect(blogPostSeo(post({ canonical_url: "mejores-auriculares-2026" })).path).toBe(
      "/blog/mejores-auriculares",
    );
    expect(blogPostSeo(post({ canonical_url: "/blog/otro" })).path).toBe("/blog/otro");
    expect(blogPostSeo(post({ canonical_url: "HTTPS://example.com/canonical" })).path).toBe(
      "HTTPS://example.com/canonical",
    );
  });

  it("usa los campos SEO propios y la organización como autor por defecto", () => {
    const seo = blogPostSeo(
      post({
        seo_title: "Título SEO",
        seo_description: "Desc SEO",
        canonical_url: "https://otro.com/x",
        og_image_url: "https://img/og.webp",
        author: null,
        category: null,
        published_at: null,
        tags: [],
        reading_time_minutes: 0,
        word_count: 0,
        excerpt: null,
      }),
    );
    expect(seo.title).toBe("Título SEO | BuenChollo Tech");
    expect(seo.description).toBe("Desc SEO");
    expect(seo.path).toBe("https://otro.com/x");
    expect(seo.image).toBe("https://img/og.webp");
    const article = plain(seo.jsonLd![0]);
    expect(article.author).toEqual({ "@id": "https://buenchollotech.com/#organization" });
    expect(article.keywords).toBeUndefined();
    expect(blogPostPath("x")).toBe("/blog/x");
  });

  it("sin imágenes ni extracto usa el título", () => {
    const seo = blogPostSeo(post({ cover_image_url: null, excerpt: null }));
    expect(seo.image).toBeNull();
    expect(seo.description).toBe("Los mejores auriculares");
  });
});

describe("blogListSeo", () => {
  it("listado indexable con sus artículos", () => {
    const seo = blogListSeo({ page: 1, hasFilters: false, posts: [{ slug: "a", title: "A" }] });
    expect(seo.path).toBe("/blog");
    expect(seo.noindex).toBe(false);
    const blog = plain(seo.jsonLd![0]);
    expect(blog.blogPost[0].url).toBe("https://buenchollotech.com/blog/a");
  });

  it("páginas siguientes con canonical propio y filtros fuera del índice", () => {
    const seo = blogListSeo({ page: 2, hasFilters: true, posts: [] });
    expect(seo.path).toBe("/blog?page=2");
    expect(seo.title).toContain("página 2");
    expect(seo.noindex).toBe(true);
  });
});

describe("schema", () => {
  it("organización y web enlazadas por @id", () => {
    expect(websiteSchema().publisher).toEqual({ "@id": organizationSchema()["@id"] });
  });

  it("FAQPage refleja las preguntas visibles", () => {
    const faq = faqSchema(SITE_FAQ);
    expect(faq.mainEntity).toHaveLength(SITE_FAQ.length);
    expect(faq.mainEntity[0]!.acceptedAnswer.text).toBe(SITE_FAQ[0]!.answer);
  });
});

describe("faqPageSeo", () => {
  it("publica las preguntas visibles como FAQPage en su propia página", async () => {
    const { faqPageSeo, FAQ_PATH } = await import("./faq");
    const seo = faqPageSeo();
    expect(seo.path).toBe(FAQ_PATH);
    expect(types(seo.jsonLd)).toEqual(["BreadcrumbList", "FAQPage"]);
  });
});
