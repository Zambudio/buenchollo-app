import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { renderWithProviders } from "@/test/utils";
import { TelegramDoubtsNotice } from "./TelegramDoubtsNotice";

const mocks = vi.hoisted(() => ({ listDoubts: vi.fn(), reviewDoubt: vi.fn() }));

vi.mock("@/services/api/telegram", async (orig) => ({
  ...(await orig<typeof import("@/services/api/telegram")>()),
  telegramApi: mocks,
}));

const doubt = (id: string, status: string, source = "auto") => ({
  id,
  title: `Chollo ${id}`,
  source,
  channel_kind: "main",
  deal_id: null,
  status,
  created_at: "2026-12-23T10:00:00Z",
});

beforeEach(() => vi.clearAllMocks());

describe("TelegramDoubtsNotice", () => {
  it("dice qué ha pasado con cada una y no deja quitar la que aún se comprueba", async () => {
    mocks.listDoubts.mockResolvedValue([
      doubt("1", "no_salio"),
      doubt("2", "sin_confirmar", "scheduled"),
      doubt("3", "pendiente", "panel"),
    ]);
    renderWithProviders(<TelegramDoubtsNotice enabled />);
    expect(
      await screen.findByRole("heading", { name: "Telegram: 3 publicaciones por revisar" }),
    ).toBeInTheDocument();
    expect(screen.getByText(/No ha salido.*Automática/)).toBeInTheDocument();
    expect(screen.getByText(/No se sabe si salió.*Programada/)).toBeInTheDocument();
    expect(screen.getByText(/Comprobando si salió.*Desde el panel/)).toBeInTheDocument();
    expect(screen.getAllByRole("button")).toHaveLength(2);
  });

  it("al revisarla desaparece", async () => {
    mocks.listDoubts.mockResolvedValueOnce([doubt("1", "no_salio")]).mockResolvedValue([]);
    mocks.reviewDoubt.mockResolvedValue(undefined);
    renderWithProviders(<TelegramDoubtsNotice enabled />);
    await userEvent.click(
      await screen.findByRole("button", { name: "Marcar como revisada: Chollo 1" }),
    );
    expect(mocks.reviewDoubt).toHaveBeenCalledWith("1");
    await waitFor(() => expect(screen.queryByText("Chollo 1")).not.toBeInTheDocument());
  });

  it("sin nada que revisar, o sin ser admin, no se ve", async () => {
    mocks.listDoubts.mockResolvedValue([]);
    const { container } = renderWithProviders(<TelegramDoubtsNotice enabled />);
    await waitFor(() => expect(mocks.listDoubts).toHaveBeenCalledTimes(1));
    expect(container).toBeEmptyDOMElement();
    renderWithProviders(<TelegramDoubtsNotice enabled={false} />);
    expect(mocks.listDoubts).toHaveBeenCalledTimes(1);
  });
});
