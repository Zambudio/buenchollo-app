import { fireEvent, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { toast } from "sonner";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/services/api/client";
import { renderWithProviders } from "@/test/utils";
import { TelegramPanel } from "./TelegramPanel";

const mocks = vi.hoisted(() => ({
  getChannels: vi.fn(),
  getCategories: vi.fn(),
  generate: vi.fn(),
  addCategory: vi.fn(),
  notify: vi.fn(),
  whatsappText: vi.fn(),
  listPublications: vi.fn(),
  cropAndUploadTelegramImage: vi.fn(),
  rotateAndUploadTelegramImage: vi.fn(),
}));

// Solo se simulan las llamadas HTTP; los métodos derivados (latestPublication) usan los mocks.
vi.mock("@/services/api/telegram", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/services/api/telegram")>();
  return { ...actual, telegramApi: { ...actual.telegramApi, ...mocks } };
});

vi.mock("../image-crop", () => ({
  cropAndUploadTelegramImage: mocks.cropAndUploadTelegramImage,
  rotateAndUploadTelegramImage: mocks.rotateAndUploadTelegramImage,
}));

beforeEach(() => {
  vi.clearAllMocks();
  // Admin primero, como lo manda la API.
  mocks.getChannels.mockResolvedValue([
    { id: "admin", name: "Canal Admin", kind: "admin" },
    { id: "main", name: "Canal General", kind: "main" },
  ]);
  mocks.getCategories.mockResolvedValue(["#Tecnología"]);
  mocks.generate.mockResolvedValue({
    text: "🍄 Chollo de prueba\n\n💶 Precio: 99.00 €",
    suggested_categories: [],
  });
  mocks.addCategory.mockResolvedValue(["#Tecnología"]);
  mocks.notify.mockResolvedValue({ ok: true });
  mocks.whatsappText.mockResolvedValue("🔥 *Versión WA*");
  mocks.listPublications.mockResolvedValue([]);
  mocks.cropAndUploadTelegramImage.mockResolvedValue(
    "https://storage.test/deal-images/telegram/cropped.jpg",
  );
});

const DEAL = {
  title: "Chollo de prueba",
  current_price: 99,
  affiliate_url: "https://amazon.es/dp/B0D9WH9WLD",
  image_url: "https://images.test/product.jpg",
};

describe("canal de destino", () => {
  it("propone el principal, lo enseña junto a los botones y publica en él", async () => {
    const user = userEvent.setup();
    renderWithProviders(<TelegramPanel dealData={DEAL} onClose={vi.fn()} onSchedule={vi.fn()} />);

    await screen.findByDisplayValue(/Chollo de prueba/);
    await waitFor(() => expect(screen.getByLabelText("Canal destino")).toHaveValue("main"));
    expect(screen.getByText(/^Destino:/)).toHaveTextContent("Canal General (principal");

    await user.click(screen.getByRole("button", { name: /publicar ahora/i }));
    await waitFor(() => expect(mocks.notify).toHaveBeenCalledOnce());
    expect(mocks.notify.mock.calls[0]?.[0]).toMatchObject({ channel_id: "main" });
  });

  it("Admin sigue disponible y se ve que es el elegido", async () => {
    const user = userEvent.setup();
    const onSchedule = vi.fn().mockResolvedValue(true);
    renderWithProviders(
      <TelegramPanel dealData={DEAL} onClose={vi.fn()} onSchedule={onSchedule} />,
    );

    await screen.findByDisplayValue(/Chollo de prueba/);
    await user.selectOptions(await screen.findByLabelText("Canal destino"), "admin");
    expect(screen.getByText(/^Destino:/)).toHaveTextContent("Canal Admin (solo administración)");

    await user.click(screen.getByRole("button", { name: /programar y guardar/i }));
    await waitFor(() => expect(onSchedule).toHaveBeenCalledOnce());
    expect(onSchedule.mock.calls[0]?.[0]).toMatchObject({ telegram_channel_id: "admin" });
  });

  it("sin saber cuál es el principal no elige ninguno", async () => {
    // Una API todavía sin actualizar no dice el tipo.
    mocks.getChannels.mockResolvedValue([{ id: "x", name: "Canal Admin" }]);
    renderWithProviders(<TelegramPanel dealData={DEAL} onClose={vi.fn()} />);

    await screen.findByDisplayValue(/Chollo de prueba/);
    expect(await screen.findByRole("option", { name: "Elige un canal" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /publicar ahora/i })).toBeDisabled();
  });

  it.each([/programar y guardar/i, /publicar ahora/i])(
    "un texto que no cabe con la foto no sale (%s)",
    async (name) => {
      const user = userEvent.setup();
      const onSchedule = vi.fn();
      const error = vi.spyOn(toast, "error");
      renderWithProviders(
        <TelegramPanel
          dealData={{ ...DEAL, initial_text: `🍄 ${"a".repeat(1100)}` }}
          onClose={vi.fn()}
          onSchedule={onSchedule}
        />,
      );
      await waitFor(() => expect(screen.getByRole("button", { name })).toBeEnabled());
      await user.click(screen.getByRole("button", { name }));
      expect(error).toHaveBeenCalledWith(expect.stringContaining("con foto, Telegram admite 1024"));
      expect(onSchedule).not.toHaveBeenCalled();
      expect(mocks.notify).not.toHaveBeenCalled();
    },
  );
});

describe("TelegramPanel", () => {
  it("con un borrador ya preparado lo carga tal cual y no regenera", async () => {
    renderWithProviders(
      <TelegramPanel
        dealData={{
          deal_id: "d1",
          title: "Chollo de prueba",
          current_price: 99,
          affiliate_url: "https://amazon.es/dp/B0D9WH9WLD",
          initial_text: "🍄 Borrador guardado",
        }}
        onClose={vi.fn()}
      />,
    );

    await screen.findByDisplayValue("🍄 Borrador guardado");
    expect(mocks.generate).not.toHaveBeenCalled();
  });

  it.each([
    [true, "(PVP recomendado 120,00 €)"],
    [undefined, "(antes 120,00 €)"],
  ])(
    "la plantilla de emergencia no llama «antes» al recomendado (%s)",
    async (recommended, line) => {
      mocks.generate.mockRejectedValue(new Error("API caída"));
      renderWithProviders(
        <TelegramPanel
          dealData={{
            title: "Chollo de prueba",
            current_price: 99,
            previous_price: 120,
            affiliate_url: "https://amazon.es/dp/B0D9WH9WLD",
            recommended,
          }}
          onClose={vi.fn()}
        />,
      );
      expect(await screen.findByDisplayValue((text) => text.includes(line))).toBeInTheDocument();
    },
  );

  it("usa la siguiente franja calculada como valor inicial", async () => {
    const nextSlot = new Date(Date.now() + 24 * 60 * 60_000);
    nextSlot.setMinutes(0, 0, 0);

    renderWithProviders(
      <TelegramPanel
        dealData={{
          title: "Chollo de prueba",
          current_price: 99,
          affiliate_url: "https://amazon.es/dp/B0D9WH9WLD",
        }}
        defaultScheduledAt={nextSlot.toISOString()}
        onClose={vi.fn()}
        onSchedule={vi.fn().mockResolvedValue(true)}
      />,
    );

    await screen.findByDisplayValue(/Chollo de prueba/);
    expect((screen.getByLabelText(/fecha y hora programada/i) as HTMLInputElement).value).toMatch(
      /:00$/,
    );
    expect(
      new Date((screen.getByLabelText(/fecha y hora programada/i) as HTMLInputElement).value),
    ).toEqual(nextSlot);
  });

  it("permite programar y guardar el post generado", async () => {
    const user = userEvent.setup();
    const onSchedule = vi.fn().mockResolvedValue(true);
    const onClose = vi.fn();

    renderWithProviders(
      <TelegramPanel
        dealData={{
          title: "Chollo de prueba",
          current_price: 99,
          affiliate_url: "https://amazon.es/dp/B0D9WH9WLD",
          image_url: "https://images.test/product.jpg",
        }}
        onClose={onClose}
        onSchedule={onSchedule}
      />,
    );

    await screen.findByDisplayValue(/Chollo de prueba/);
    const scheduleInput = screen.getByLabelText(/fecha y hora programada/i);
    expect(scheduleInput).toHaveValue();
    expect((scheduleInput as HTMLInputElement).value).toMatch(/:00$/);

    await user.click(screen.getByRole("button", { name: /programar y guardar/i }));

    await waitFor(() => expect(onSchedule).toHaveBeenCalledOnce());
    const request = onSchedule.mock.calls[0]?.[0];
    expect(request).toMatchObject({
      text: expect.stringContaining("Chollo de prueba"),
      image_url: "https://images.test/product.jpg",
      telegram_channel_id: "main",
    });
    expect(onClose).toHaveBeenCalledOnce();
  });

  it("no permite programar después de la caducidad", async () => {
    const user = userEvent.setup();
    const onSchedule = vi.fn().mockResolvedValue(true);
    const expiresAt = new Date(Date.now() + 60 * 60_000);
    const scheduledAt = new Date(Date.now() + 2 * 60 * 60_000);
    scheduledAt.setMinutes(0, 0, 0);

    renderWithProviders(
      <TelegramPanel
        dealData={{
          title: "Chollo de prueba",
          current_price: 99,
          affiliate_url: "https://amazon.es/dp/B0D9WH9WLD",
          expires_at: expiresAt.toISOString(),
        }}
        defaultScheduledAt={scheduledAt.toISOString()}
        onClose={vi.fn()}
        onSchedule={onSchedule}
      />,
    );

    await screen.findByDisplayValue(/Chollo de prueba/);
    await user.click(screen.getByRole("button", { name: /programar y guardar/i }));

    expect(onSchedule).not.toHaveBeenCalled();
  });

  it("guarda el recorte aceptado y usa su URL al programar", async () => {
    const user = userEvent.setup();
    const onSchedule = vi.fn().mockResolvedValue(true);

    renderWithProviders(
      <TelegramPanel
        dealData={{
          title: "Chollo de prueba",
          current_price: 99,
          affiliate_url: "https://amazon.es/dp/B0D9WH9WLD",
          image_url: "https://images.test/original.jpg",
        }}
        onClose={vi.fn()}
        onSchedule={onSchedule}
      />,
    );

    await screen.findByDisplayValue(/Chollo de prueba/);
    await user.click(screen.getByRole("button", { name: /^recortar$/i }));
    expect(screen.getByRole("dialog", { name: /recortar imagen/i })).toBeInTheDocument();

    const selectionLayer = screen.getByTestId("crop-selection-layer");
    vi.spyOn(selectionLayer, "getBoundingClientRect").mockReturnValue({
      x: 0,
      y: 0,
      left: 0,
      top: 0,
      right: 100,
      bottom: 100,
      width: 100,
      height: 100,
      toJSON: () => ({}),
    });
    // El marco empieza en la imagen entera: sin tocarlo no hay nada que recortar.
    expect(screen.getByRole("button", { name: /aceptar recorte/i })).toBeDisabled();
    const drag = (handle: string, from: [number, number], to: [number, number]) => {
      fireEvent(
        screen.getByTestId(`crop-handle-${handle}`),
        new MouseEvent("pointerdown", { bubbles: true, clientX: from[0], clientY: from[1] }),
      );
      fireEvent(
        selectionLayer,
        new MouseEvent("pointermove", { bubbles: true, clientX: to[0], clientY: to[1] }),
      );
      fireEvent(
        selectionLayer,
        new MouseEvent("pointerup", { bubbles: true, clientX: to[0], clientY: to[1] }),
      );
    };
    drag("nw", [0, 0], [10, 20]);
    drag("se", [100, 100], [90, 80]);

    await user.click(screen.getByRole("button", { name: /aceptar recorte/i }));

    await waitFor(() => expect(mocks.cropAndUploadTelegramImage).toHaveBeenCalledOnce());
    const [sourceUrl, crop] = mocks.cropAndUploadTelegramImage.mock.calls[0] ?? [];
    expect(sourceUrl).toBe("https://images.test/original.jpg");
    expect(crop).toMatchObject({ x: 0.1, y: 0.2, width: 0.8 });
    expect(crop.height).toBeCloseTo(0.6);
    expect(await screen.findByText(/recortada/i)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /programar y guardar/i }));

    await waitFor(() => expect(onSchedule).toHaveBeenCalledOnce());
    expect(onSchedule.mock.calls[0]?.[0]).toMatchObject({
      image_url: "https://storage.test/deal-images/telegram/cropped.jpg",
    });
  });

  it("descarta la selección al cancelar el recorte", async () => {
    const user = userEvent.setup();

    renderWithProviders(
      <TelegramPanel
        dealData={{
          title: "Chollo de prueba",
          current_price: 99,
          affiliate_url: "https://amazon.es/dp/B0D9WH9WLD",
          image_url: "https://images.test/original.jpg",
        }}
        onClose={vi.fn()}
      />,
    );

    await screen.findByDisplayValue(/Chollo de prueba/);
    await user.click(screen.getByRole("button", { name: /^recortar$/i }));
    await user.click(screen.getByRole("button", { name: /^cancelar$/i }));

    expect(screen.queryByRole("dialog", { name: /recortar imagen/i })).not.toBeInTheDocument();
    expect(mocks.cropAndUploadTelegramImage).not.toHaveBeenCalled();
  });

  it("elimina imágenes y programa solo con las restantes", async () => {
    const user = userEvent.setup();
    const onSchedule = vi.fn().mockResolvedValue(true);

    renderWithProviders(
      <TelegramPanel
        dealData={{
          title: "Chollo de prueba",
          current_price: 99,
          affiliate_url: "https://amazon.es/dp/B0D9WH9WLD",
          images: [
            "https://images.test/a.jpg",
            "https://images.test/b.jpg",
            "https://images.test/c.jpg",
          ],
        }}
        onClose={vi.fn()}
        onSchedule={onSchedule}
      />,
    );

    await screen.findByDisplayValue(/Chollo de prueba/);
    await user.click(screen.getByRole("button", { name: "Eliminar imagen 2" }));
    expect(screen.getByText(/imagen \(1 \/ 2\)/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /eliminar imagen actual/i }));
    expect(screen.getByRole("button", { name: /eliminar imagen actual/i })).toBeDisabled();

    await user.click(screen.getByRole("button", { name: /programar y guardar/i }));

    await waitFor(() => expect(onSchedule).toHaveBeenCalledOnce());
    expect(onSchedule.mock.calls[0]?.[0]).toMatchObject({
      image_url: "https://images.test/c.jpg",
      images: ["https://images.test/c.jpg"],
    });
  });

  it("no programa con más de 20 imágenes", async () => {
    const user = userEvent.setup();
    const onSchedule = vi.fn().mockResolvedValue(true);
    const images = Array.from({ length: 21 }, (_, i) => `https://images.test/${i}.jpg`);

    renderWithProviders(
      <TelegramPanel
        dealData={{
          title: "Chollo de prueba",
          current_price: 99,
          affiliate_url: "https://amazon.es/dp/B0D9WH9WLD",
          images,
        }}
        onClose={vi.fn()}
        onSchedule={onSchedule}
      />,
    );

    await screen.findByDisplayValue(/Chollo de prueba/);
    expect(screen.getByText(/máximo 20 imágenes para programar/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /programar y guardar/i }));
    expect(onSchedule).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: "Eliminar imagen 21" }));
    await user.click(screen.getByRole("button", { name: /programar y guardar/i }));
    await waitFor(() => expect(onSchedule).toHaveBeenCalledOnce());
    expect(onSchedule.mock.calls[0]?.[0].images).toHaveLength(20);
  });

  it("gira la imagen 90° y sustituye la original al programar", async () => {
    const user = userEvent.setup();
    const onSchedule = vi.fn().mockResolvedValue(true);
    mocks.rotateAndUploadTelegramImage.mockResolvedValue(
      "https://storage.test/deal-images/telegram/rotated.jpg",
    );

    renderWithProviders(
      <TelegramPanel
        dealData={{
          title: "Chollo de prueba",
          current_price: 99,
          affiliate_url: "https://amazon.es/dp/B0D9WH9WLD",
          images: ["https://images.test/a.jpg", "https://images.test/b.jpg"],
        }}
        onClose={vi.fn()}
        onSchedule={onSchedule}
      />,
    );

    await screen.findByDisplayValue(/Chollo de prueba/);
    await user.click(screen.getByRole("button", { name: /girar 90°/i }));

    await waitFor(() =>
      expect(mocks.rotateAndUploadTelegramImage).toHaveBeenCalledWith("https://images.test/a.jpg"),
    );
    expect(await screen.findByText(/girada/i)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /programar y guardar/i }));
    await waitFor(() => expect(onSchedule).toHaveBeenCalledOnce());
    expect(onSchedule.mock.calls[0]?.[0]).toMatchObject({
      image_url: "https://storage.test/deal-images/telegram/rotated.jpg",
      images: [
        "https://storage.test/deal-images/telegram/rotated.jpg",
        "https://images.test/b.jpg",
      ],
    });
  });
});

describe("TelegramPanel · registro de publicaciones", () => {
  it("publica indicando el chollo y el enlace para registrar la publicación", async () => {
    renderWithProviders(
      <TelegramPanel
        dealData={{
          deal_id: "deal-1",
          title: "Chollo de prueba",
          current_price: 99,
          affiliate_url: "https://amazon.es/dp/B0D9WH9WLD",
        }}
        onClose={vi.fn()}
      />,
    );
    await screen.findByDisplayValue(/Chollo de prueba/);
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /PUBLICAR AHORA/ })).toBeEnabled(),
    );
    await userEvent.click(screen.getByRole("button", { name: /PUBLICAR AHORA/ }));

    await waitFor(() => expect(mocks.notify).toHaveBeenCalled());
    expect(mocks.notify.mock.calls[0]?.[0]).toMatchObject({
      deal_id: "deal-1",
      affiliate_url: "https://amazon.es/dp/B0D9WH9WLD",
    });
  });

  it("envía precio actual, anterior y tienda para la tarjeta de oferta", async () => {
    renderWithProviders(
      <TelegramPanel
        dealData={{
          deal_id: "deal-1",
          title: "Chollo de prueba",
          current_price: 18.51,
          previous_price: 29.99,
          store_name: "Amazon",
          affiliate_url: "https://amazon.es/dp/B0D9WH9WLD",
        }}
        onClose={vi.fn()}
      />,
    );
    await screen.findByDisplayValue(/Chollo de prueba/);
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /PUBLICAR AHORA/ })).toBeEnabled(),
    );
    await userEvent.click(screen.getByRole("button", { name: /PUBLICAR AHORA/ }));

    await waitFor(() => expect(mocks.notify).toHaveBeenCalled());
    expect(mocks.notify.mock.calls[0]?.[0]).toMatchObject({
      current_price: 18.51,
      previous_price: 29.99,
      store_name: "Amazon",
    });
  });

  it("reintenta con la misma clave y solo repite con otra si se confirma", async () => {
    const error = vi.spyOn(toast, "error");
    mocks.notify
      .mockRejectedValueOnce(new ApiError(503, "Sin conexión", null))
      .mockRejectedValueOnce(new ApiError(409, "Acaba de salir", { code: "ALREADY_PUBLISHED" }));
    renderWithProviders(
      <TelegramPanel
        dealData={{
          title: "Chollo de prueba",
          current_price: 99,
          affiliate_url: "https://amazon.es/dp/B0D9WH9WLD",
        }}
        onClose={vi.fn()}
      />,
    );
    await screen.findByDisplayValue(/Chollo de prueba/);
    const publish = () => screen.getByRole("button", { name: /PUBLICAR AHORA/ });
    for (const times of [1, 2]) {
      await waitFor(() => expect(publish()).toBeEnabled());
      await userEvent.click(publish());
      await waitFor(() => expect(error).toHaveBeenCalledTimes(times));
    }
    expect(error.mock.calls[0]?.[1]).not.toHaveProperty("action");

    const { action } = error.mock.calls[1]?.[1] as unknown as {
      action: { onClick: () => void };
    };
    action.onClick();
    await waitFor(() => expect(mocks.notify).toHaveBeenCalledTimes(3));
    const [first, retry, repeat] = mocks.notify.mock.calls.map(([data]) => data);
    expect(first).toMatchObject({ confirm_repeat: false });
    expect(retry.publication_key).toBe(first.publication_key);
    expect(repeat.publication_key).not.toBe(first.publication_key);
    expect(repeat.confirm_repeat).toBe(true);
  });

  it("muestra la última publicación del chollo y permite reutilizar su texto", async () => {
    mocks.listPublications.mockResolvedValue([
      {
        id: "p1",
        deal_id: "deal-1",
        channel_kind: "main",
        source: "panel",
        text: "🍄 Texto que publiqué",
        image_url: null,
        price: 89,
        previous_price: null,
        discount_percentage: null,
        sent_at: "2026-11-01T10:00:00Z",
        repriced_text: "🍄 Texto que publiqué con precio actual",
      },
    ]);
    renderWithProviders(
      <TelegramPanel
        dealData={{ deal_id: "deal-1", title: "Chollo de prueba", current_price: 99 }}
        onClose={vi.fn()}
      />,
    );
    await screen.findByDisplayValue(/Chollo de prueba/);
    expect(mocks.listPublications).toHaveBeenCalledWith("deal-1");
    await userEvent.click(
      await screen.findByRole("button", { name: /Usar la última publicación/ }),
    );

    // Con el precio corregido, nunca el precio antiguo de la publicación
    expect(screen.getByDisplayValue(/Texto que publiqué con precio actual/)).toBeInTheDocument();
  });

  it("sin chollo guardado no consulta publicaciones", async () => {
    renderWithProviders(
      <TelegramPanel
        dealData={{ title: "Chollo de prueba", current_price: 99 }}
        onClose={vi.fn()}
      />,
    );
    await screen.findByDisplayValue(/Chollo de prueba/);
    expect(mocks.listPublications).not.toHaveBeenCalled();
  });

  describe("versión WhatsApp", () => {
    const dealData = {
      title: "Chollo de prueba",
      current_price: 99,
      affiliate_url: "https://amazon.es/dp/B0D9WH9WLD",
    };

    it("muestra la versión de WhatsApp que devuelve la generación", async () => {
      mocks.generate.mockResolvedValue({
        text: "🍄 Chollo de prueba",
        suggested_categories: [],
        whatsapp_text: "🔥 *Chollo WA*",
      });

      renderWithProviders(<TelegramPanel dealData={dealData} onClose={vi.fn()} />);

      expect(await screen.findByLabelText(/versión whatsapp/i)).toHaveValue("🔥 *Chollo WA*");
    });

    it("se actualiza al editar el texto de Telegram", async () => {
      renderWithProviders(<TelegramPanel dealData={dealData} onClose={vi.fn()} />);
      const telegram = await screen.findByDisplayValue(/Chollo de prueba/);

      fireEvent.change(telegram, { target: { value: "🍄 Editado a mano" } });

      await waitFor(() => expect(mocks.whatsappText).toHaveBeenCalledWith("🍄 Editado a mano"));
      expect(await screen.findByLabelText(/versión whatsapp/i)).toHaveValue("🔥 *Versión WA*");
    });

    it("si se edita a mano deja de sincronizarse hasta pedirlo", async () => {
      const user = userEvent.setup();
      renderWithProviders(<TelegramPanel dealData={dealData} onClose={vi.fn()} />);
      const telegram = await screen.findByDisplayValue(/Chollo de prueba/);
      const whatsapp = await screen.findByLabelText(/versión whatsapp/i);
      await waitFor(() => expect(whatsapp).toHaveValue("🔥 *Versión WA*"));

      fireEvent.change(whatsapp, { target: { value: "Mi texto WA" } });
      mocks.whatsappText.mockClear();
      fireEvent.change(telegram, { target: { value: "🍄 Otro" } });
      await new Promise((resolve) => setTimeout(resolve, 700));
      expect(mocks.whatsappText).not.toHaveBeenCalled();
      expect(whatsapp).toHaveValue("Mi texto WA");

      await user.click(screen.getByRole("button", { name: /sincronizar con telegram/i }));
      await waitFor(() => expect(mocks.whatsappText).toHaveBeenCalledWith("🍄 Otro"));
      await waitFor(() => expect(whatsapp).toHaveValue("🔥 *Versión WA*"));
    });

    it("al publicar manda también la versión WhatsApp para el canal Admin", async () => {
      const user = userEvent.setup();
      mocks.notify.mockResolvedValue({ ok: true, whatsapp_sent: true });
      renderWithProviders(<TelegramPanel dealData={dealData} onClose={vi.fn()} />);
      const whatsapp = await screen.findByLabelText(/versión whatsapp/i);
      await waitFor(() => expect(whatsapp).toHaveValue("🔥 *Versión WA*"));
      fireEvent.change(whatsapp, { target: { value: "Mi versión WA" } });

      await waitFor(() =>
        expect(screen.getByRole("button", { name: /PUBLICAR AHORA/ })).toBeEnabled(),
      );
      await user.click(screen.getByRole("button", { name: /PUBLICAR AHORA/ }));

      await waitFor(() => expect(mocks.notify).toHaveBeenCalled());
      expect(mocks.notify.mock.calls[0]?.[0]).toMatchObject({ whatsapp_text: "Mi versión WA" });
    });

    it("si Telegram no confirma el envío, no dice que se ha publicado", async () => {
      const user = userEvent.setup();
      const warning = vi.spyOn(toast, "warning");
      const success = vi.spyOn(toast, "success");
      mocks.notify.mockResolvedValue({ ok: false, unconfirmed: true });
      renderWithProviders(<TelegramPanel dealData={dealData} onClose={vi.fn()} />);
      const publish = await screen.findByRole("button", { name: /PUBLICAR AHORA/ });
      await waitFor(() => expect(publish).toBeEnabled());
      await user.click(publish);

      await waitFor(() =>
        expect(warning).toHaveBeenCalledWith(
          expect.stringMatching(/sin confirmar/i),
          expect.anything(),
        ),
      );
      expect(success).not.toHaveBeenCalled();
    });

    it("copia el texto de WhatsApp al portapapeles", async () => {
      const user = userEvent.setup();
      const writeText = vi.spyOn(navigator.clipboard, "writeText").mockResolvedValue();
      renderWithProviders(<TelegramPanel dealData={dealData} onClose={vi.fn()} />);
      const whatsapp = await screen.findByLabelText(/versión whatsapp/i);
      await waitFor(() => expect(whatsapp).toHaveValue("🔥 *Versión WA*"));

      await user.click(screen.getByRole("button", { name: /^copiar$/i }));

      expect(writeText).toHaveBeenCalledWith("🔥 *Versión WA*");
    });
  });
});
