import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import {
  createMemoryHistory,
  createRootRoute,
  createRouter,
  RouterProvider,
} from "@tanstack/react-router";
import { beforeEach, expect, it, vi } from "vitest";
import { renderWithProviders } from "@/test/utils";

const mocks = vi.hoisted(() => ({ getBySlug: vi.fn(), listComments: vi.fn() }));
vi.mock("@/services/api/deals", () => ({
  dealsService: { getBySlug: mocks.getBySlug, search: vi.fn().mockResolvedValue([]) },
  favoritesApi: {},
}));
vi.mock("@/services/api/comments", () => ({ commentsApi: { list: mocks.listComments } }));
vi.mock("@/hooks/useAuth", () => ({ useAuth: () => ({ user: null, isAdmin: false }) }));
vi.mock("@/components/layout/Layout", () => ({
  Layout: ({ children }: { children: React.ReactNode }) => <main>{children}</main>,
}));
vi.mock("@/features/alerts/components/RecommendedAlertsBlock", () => ({
  RecommendedAlertsBlock: () => null,
}));
// jsdom no mide: el carrusel real (embla) no aporta nada aquí.
vi.mock("@/components/ui/carousel", () => {
  const Box = ({ children }: { children: React.ReactNode }) => <div>{children}</div>;
  return { Carousel: Box, CarouselContent: Box, CarouselItem: Box };
});

const { Route } = await import("@/routes/chollo.$slug");

const deal = (slug: string, photos: number) => ({
  id: `id-${slug}`,
  slug,
  title: `Chollo ${slug}`,
  description: null,
  short_description: null,
  current_price: 10,
  previous_price: 20,
  discount_percentage: 50,
  image_url: `https://img.test/${slug}-1.webp`,
  images: Array.from({ length: photos }, (_, i) => `https://img.test/${slug}-${i + 1}.webp`),
  affiliate_url: "https://www.amazon.es/dp/B0ABCDE123",
  status: "active",
  published_at: "2026-12-20T10:00:00Z",
  temperature: 0,
  votes_up: 0,
  votes_down: 0,
  comment_count: 0,
  store: null,
  category: null,
});
const comment = (content: string) => ({
  id: content,
  user_id: "u",
  parent_id: null,
  content,
  votes_up: 0,
  votes_down: 0,
  created_at: "2026-12-20T10:00:00Z",
  author: { display_name: "u", avatar_url: null },
  my_vote: 0,
});

beforeEach(() => {
  window.scrollTo = vi.fn() as never;
  mocks.getBySlug.mockImplementation(async (slug: string) => deal(slug, slug === "a" ? 5 : 2));
});

it("al pasar de una ficha a otra no se arrastran la foto ni los comentarios", async () => {
  let answerA = (_: unknown[]) => {};
  mocks.listComments.mockImplementation((id: string) =>
    id === "id-a"
      ? new Promise((resolve) => (answerA = resolve))
      : Promise.resolve([comment("comentario de b")]),
  );
  const root = createRootRoute();
  const route = Route.update({
    id: "/chollo/$slug",
    path: "/chollo/$slug",
    getParentRoute: () => root,
  } as never);
  const router = createRouter({
    routeTree: root.addChildren([route as never]),
    history: createMemoryHistory({ initialEntries: ["/chollo/a"] }),
  });
  await router.load();
  renderWithProviders(<RouterProvider router={router as never} />);

  await userEvent.click(await screen.findByRole("button", { name: "Ver foto 5" }));
  expect(screen.getByText(/^5\s*\/\s*5$/)).toBeInTheDocument();

  await act(() => router.navigate({ to: "/chollo/b" } as never));
  expect(await screen.findByText(/^1\s*\/\s*2$/)).toBeInTheDocument();
  expect(await screen.findByText("comentario de b")).toBeInTheDocument();

  await act(async () => answerA([comment("comentario de a")]));
  await waitFor(() => expect(screen.queryByText("comentario de a")).not.toBeInTheDocument());
  expect(screen.getByText("comentario de b")).toBeInTheDocument();
});

it("una ficha sin oferta se ve como un producto normal, sin avisos rojos", async () => {
  mocks.listComments.mockResolvedValue([]);
  mocks.getBySlug.mockResolvedValue({
    ...deal("c", 1),
    status: "expired",
    offer_end_reason: "expired_date",
    availability: "available",
    last_price_check_at: new Date(Date.now() - 2 * 3_600_000).toISOString(),
    expires_at: "2026-12-01T00:00:00Z",
    store: { id: "s", name: "Amazon", slug: "amazon" },
  });
  const root = createRootRoute();
  const route = Route.update({
    id: "/chollo/$slug",
    path: "/chollo/$slug",
    getParentRoute: () => root,
  } as never);
  const router = createRouter({
    routeTree: root.addChildren([route as never]),
    history: createMemoryHistory({ initialEntries: ["/chollo/c"] }),
  });
  await router.load();
  const { container } = renderWithProviders(<RouterProvider router={router as never} />);

  const cta = await screen.findByRole("link", { name: "Ver Chollo c en Amazon" });
  expect(cta).toHaveClass("btn-cta");
  expect(cta).toHaveAttribute("href", "https://www.amazon.es/dp/B0ABCDE123");
  expect(screen.getByText("Actualmente no está en oferta")).toBeInTheDocument();
  expect(screen.getByText(/comprobado hace 2 h/)).toBeInTheDocument();
  expect(screen.queryByText(/-50%|Termina|Ir a la oferta/)).not.toBeInTheDocument();
  expect(container.querySelector(".product-summary")!.className).not.toContain("alert-red");
  expect(screen.getByRole("heading", { level: 1 }).className).not.toContain("muted");
});
