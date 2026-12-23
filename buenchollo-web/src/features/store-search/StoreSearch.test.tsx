import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { StoreSearch } from "@/features/store-search/StoreSearch";
import { ApiError } from "@/services/api/client";
import {
  storeSearchService,
  type OtherStore,
  type StoreSearchResult,
} from "@/services/api/store-search";
import { renderWithProviders } from "@/test/utils";

vi.mock("@/services/api/store-search", () => ({
  storeSearchService: { status: vi.fn(), search: vi.fn(), trackClick: vi.fn() },
}));

const api = vi.mocked(storeSearchService);

const AMAZON_OFFER = {
  title: "Sony WH-1000XM5 Negro",
  url: "https://www.amazon.es/dp/B09Y2MYL5C?tag=x-21",
  click_token: "ta",
  new_price: "227.00",
  used_price: "199.00",
  refurbished: false,
  image_url: "https://m.media-amazon.com/images/I/a.jpg",
};
const COOLMOD: OtherStore = {
  key: "awin-1",
  name: "Coolmod",
  status: "ok",
  updated_at: "2026-12-22T07:03:00Z",
};

const TITLE = "No lo tenemos entre nuestros chollos";

const RESULT: StoreSearchResult = {
  query: "sony wh-1000xm5",
  amazon: {
    status: "ok",
    checked_at: "2026-12-23T09:31:00Z",
    offers: [AMAZON_OFFER],
  },
  stores: [COOLMOD],
  offers: [
    {
      store: "awin-1",
      store_name: "Coolmod",
      title: "Sony WH-1000XM5 Auriculares",
      url: "https://www.awin1.com/pclick.php?p=1",
      click_token: "tc",
      price: "259.94",
      shipping: "3.94",
      in_stock: false,
      refurbished: true,
      updated_at: "2026-12-22T07:03:00Z",
    },
  ],
};

const result = (patch: Partial<StoreSearchResult>): StoreSearchResult => ({ ...RESULT, ...patch });

async function open(prominent = true) {
  renderWithProviders(
    <StoreSearch query="sony wh-1000xm5" highlight={prominent ? TITLE : undefined} ready />,
  );
  fireEvent.click(await screen.findByRole("button", { name: /buscar en otras tiendas/i }));
}

beforeEach(() => {
  vi.clearAllMocks();
  api.status.mockResolvedValue({ enabled: true });
  api.search.mockResolvedValue(RESULT);
});

describe("StoreSearch", () => {
  it("no consulta ninguna tienda hasta que se pulsa", async () => {
    renderWithProviders(<StoreSearch query="sony" highlight={TITLE} ready />);
    await screen.findByRole("button", { name: /buscar en otras tiendas/i });
    expect(api.search).not.toHaveBeenCalled();
  });

  it("es un bloque destacado sin resultados propios y una opción discreta si los hay", async () => {
    const { unmount } = renderWithProviders(<StoreSearch query="sony" highlight={TITLE} ready />);
    expect(await screen.findByRole("heading", { name: /no lo tenemos/i })).toBeInTheDocument();
    unmount();
    renderWithProviders(<StoreSearch query="sony" ready />);
    await screen.findByRole("button", { name: /buscar en otras tiendas/i });
    expect(screen.queryByRole("heading")).toBeNull();
  });

  it.each([
    ["apagada", () => api.status.mockResolvedValue({ enabled: false })],
    ["sin respuesta del servidor", () => api.status.mockRejectedValue(new Error("red"))],
  ])("con la función %s no aparece nada", async (_name, arrange) => {
    arrange();
    const { container } = renderWithProviders(<StoreSearch query="sony" highlight={TITLE} ready />);
    await waitFor(() => expect(api.status).toHaveBeenCalled());
    expect(container.querySelector("button")).toBeNull();
  });

  it("no aparece mientras se buscan nuestros chollos", async () => {
    renderWithProviders(<StoreSearch query="sony" highlight={TITLE} ready={false} />);
    await waitFor(() => expect(api.status).toHaveBeenCalled());
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("separa Amazon del resto, con nuevo, usado, hora y aviso de cambio", async () => {
    await open();
    const amazon = await screen.findByRole("region", { name: "Amazon" });
    expect(within(amazon).getByText(/227/)).toBeInTheDocument();
    expect(within(amazon).getByText(/199/)).toBeInTheDocument();
    expect(within(amazon).getByText(/10:31/)).toBeInTheDocument();
    expect(within(amazon).getByText(/pueden cambiar/i)).toBeInTheDocument();
    expect(within(amazon).queryByText(/coolmod/i)).toBeNull();

    const others = screen.getByRole("region", { name: "Otras tiendas" });
    expect(within(others).getByText(/259,94/)).toBeInTheDocument();
    expect(within(others).getByText(/agotado/i)).toBeInTheDocument();
    expect(within(others).getByText(/reacondicionado/i)).toBeInTheDocument();
    expect(within(others).getByText(/8:03/)).toBeInTheDocument();
    expect(within(others).queryByText(/amazon/i)).toBeNull();
    expect(within(others).queryByRole("img")).toBeNull();
  });

  it("los enlaces van directos a la tienda, marcados como afiliados, y cuentan el clic", async () => {
    await open();
    const link = await screen.findByRole("link", { name: /negro en amazon/i });
    expect(link).toHaveAttribute("href", AMAZON_OFFER.url);
    expect(link).toHaveAttribute("rel", "noopener noreferrer nofollow sponsored");
    expect(screen.getByText(/podemos recibir una comisión/i)).toBeInTheDocument();
    fireEvent.click(link);
    expect(api.trackClick).toHaveBeenCalledWith("amazon", AMAZON_OFFER);
    fireEvent.click(screen.getByRole("link", { name: /en coolmod/i }));
    expect(api.trackClick).toHaveBeenLastCalledWith("awin-1", RESULT.offers[0]);
  });

  it("regresión: un reacondicionado de Amazon no se presenta como nuevo", async () => {
    const offers = [{ ...AMAZON_OFFER, refurbished: true, used_price: null }];
    api.search.mockResolvedValue(result({ amazon: { ...RESULT.amazon, offers } }));
    await open();
    const amazon = await screen.findByRole("region", { name: "Amazon" });
    expect(within(amazon).getByText("Reacondicionado")).toBeInTheDocument();
    expect(within(amazon).queryByText("Nuevo")).toBeNull();
  });

  it("regresión: con horas distintas cada artículo enseña la suya", async () => {
    const offers = [
      RESULT.offers[0]!,
      { ...RESULT.offers[0]!, url: "https://x/2", updated_at: "2026-12-20T12:15:00Z" },
    ];
    api.search.mockResolvedValue(result({ offers }));
    await open();
    const others = await screen.findByRole("region", { name: "Otras tiendas" });
    expect(within(others).getByText(/20 de diciembre.*13:15/)).toBeInTheDocument();
    expect(within(others).getByText(/22 de diciembre.*8:03/)).toBeInTheDocument();
  });

  it.each([
    ["3.94", /\+ 3,94\s€ de envío aparte/],
    ["0.00", "Envío gratis"],
    [null, "Envío no indicado"],
  ])("dice qué pasa con el envío (%s)", async (shipping, text) => {
    api.search.mockResolvedValue(result({ offers: [{ ...RESULT.offers[0]!, shipping }] }));
    await open();
    expect(await screen.findByText(text)).toBeInTheDocument();
    expect(screen.getByText(/con el envío incluido si la tienda lo indica/)).toBeInTheDocument();
  });

  it("la hora común es la de los artículos, no la del catálogo", async () => {
    const offers = [{ ...RESULT.offers[0]!, updated_at: "2026-12-20T12:15:00Z" }];
    api.search.mockResolvedValue(result({ offers }));
    await open();
    expect(await screen.findByText(/Precios de Coolmod del 20 de diciembre/)).toBeInTheDocument();
    expect(screen.queryByText(/22 de diciembre/)).toBeNull();
  });

  it("si solo hay usado no se presenta como precio nuevo", async () => {
    const offers = [{ ...AMAZON_OFFER, new_price: null }];
    api.search.mockResolvedValue(result({ amazon: { ...RESULT.amazon, offers } }));
    await open();
    const amazon = await screen.findByRole("region", { name: "Amazon" });
    expect(within(amazon).getByText("Usado")).toBeInTheDocument();
    expect(within(amazon).queryByText("Nuevo")).toBeNull();
  });

  it.each([
    ["limit", /límite de consultas a Amazon/i],
    ["unavailable", /Amazon no responde/i],
    ["empty", /No hemos encontrado este producto en Amazon/i],
  ] as const)("Amazon en «%s» se explica y no oculta las demás tiendas", async (status, text) => {
    api.search.mockResolvedValue(result({ amazon: { status, checked_at: null, offers: [] } }));
    await open();
    expect(await screen.findByText(text)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /en coolmod/i })).toBeInTheDocument();
  });

  it("si falla Coolmod, Amazon se sigue viendo", async () => {
    const stores = [{ ...COOLMOD, status: "unavailable" as const }];
    api.search.mockResolvedValue(result({ stores, offers: [] }));
    await open();
    expect(await screen.findByText(/Coolmod no está disponible/i)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /en amazon/i })).toBeInTheDocument();
  });

  it("regresión: si no se ha podido mirar todo no se afirma que no lo tiene", async () => {
    api.search.mockResolvedValue(
      result({ stores: [{ ...COOLMOD, status: "incomplete" }], offers: [] }),
    );
    await open();
    expect(await screen.findByText(/muchos artículos parecidos en Coolmod/)).toBeInTheDocument();
    expect(screen.queryByText(/no hemos encontrado este producto en Coolmod/i)).toBeNull();
    expect(screen.queryByText(/Coolmod no está disponible/)).toBeNull();
  });

  it("solo la tienda que lo necesita avisa de disponibilidad y envío por confirmar", async () => {
    const offer = RESULT.offers[0]!;
    const carrefour = {
      ...offer,
      store: "awin-2",
      store_name: "Carrefour",
      url: "https://www.awin1.com/pclick.php?p=2",
      shipping: null,
      in_stock: null,
      unconfirmed: true,
    };
    const other = { ...offer, in_stock: true, unconfirmed: false };
    api.search.mockResolvedValue(
      result({
        stores: [COOLMOD, { ...COOLMOD, key: "awin-2", name: "Carrefour" }],
        offers: [other, carrefour],
      }),
    );
    await open();
    const notice = "Disponibilidad y envío por confirmar en la tienda";
    const rows = within(await screen.findByRole("region", { name: "Otras tiendas" })).getAllByRole(
      "listitem",
    );
    expect(within(rows[0]!).queryByText(notice)).toBeNull();
    expect(within(rows[0]!).getByText("Disponible")).toBeInTheDocument();
    expect(within(rows[1]!).getByText(notice)).toBeInTheDocument();
    expect(within(rows[1]!).queryByText(/^disponible$|envío no indicado/i)).toBeNull();
  });

  it("avisa mientras busca y lleva allí el foco", async () => {
    api.search.mockReturnValue(new Promise(() => undefined));
    await open();
    expect(screen.getByRole("status")).toHaveTextContent(/consultando/i);
    expect(screen.getByRole("heading", { name: /en otras tiendas/i })).toHaveFocus();
  });

  it.each([
    [new ApiError(429, "x", null), /muchas búsquedas/i],
    [new ApiError(400, "Escribe el nombre de un producto.", null), /nombre de un producto/i],
    [new ApiError(500, "API Error: 500", null), /no hemos podido/i],
    [new DOMException("t", "AbortError"), /no hemos podido/i],
  ])("explica el error y deja reintentar", async (error, text) => {
    api.search.mockRejectedValueOnce(error);
    await open();
    expect(await screen.findByRole("alert")).toHaveTextContent(text);
    fireEvent.click(screen.getByRole("button", { name: /volver a intentarlo/i }));
    expect(await screen.findByRole("region", { name: "Amazon" })).toBeInTheDocument();
  });
});
