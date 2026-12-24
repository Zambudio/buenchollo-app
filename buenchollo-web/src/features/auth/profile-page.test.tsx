import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { authApi } from "@/services/api/auth";

const mocks = vi.hoisted(() => ({ auth: {} as Record<string, unknown> }));

vi.mock("@tanstack/react-router", () => ({
  createFileRoute: () => (options: Record<string, unknown>) => ({ options }),
  useNavigate: () => vi.fn(),
}));
vi.mock("@/components/layout/Layout", () => ({
  Layout: ({ children }: { children: React.ReactNode }) => <main>{children}</main>,
}));
vi.mock("@/hooks/useAuth", () => ({ useAuth: () => mocks.auth }));
vi.mock("@/services/api/auth", () => ({
  authApi: { getMyProfile: vi.fn(), updateMyProfile: vi.fn() },
}));
vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn() } }));

const { Route } = await import("@/routes/perfil");
const ProfilePage = Route.options.component as React.ComponentType;

/** Objetos nuevos en cada llamada, como los que entrega cada evento de sesión. */
function authFor(id: string, displayName = `Nombre ${id}`) {
  return {
    user: {
      id,
      email: `${id}@example.com`,
      user_metadata: { avatar_url: "https://example.com/google.png" },
    },
    me: { user_id: id, display_name: displayName, avatar_url: null },
    loading: false,
    refreshMe: vi.fn().mockResolvedValue(undefined),
    signOut: vi.fn(),
  };
}

const profileFor = (id: string) => ({
  user_id: id,
  display_name: `Nombre ${id}`,
  bio: `Biografía ${id}`,
  avatar_url: `https://example.com/${id}.png`,
  username: null,
});

const avatar = (container: HTMLElement) => container.querySelector("img")?.getAttribute("src");

beforeEach(() => {
  vi.clearAllMocks();
  mocks.auth = authFor("u1");
  vi.mocked(authApi.getMyProfile).mockResolvedValue(profileFor("u1"));
  vi.mocked(authApi.updateMyProfile).mockResolvedValue(profileFor("u1"));
});

describe("Mi perfil", () => {
  it("volver a la pestaña no borra los cambios sin guardar", async () => {
    const { rerender } = render(<ProfilePage />);
    const bio = await screen.findByDisplayValue("Biografía u1");
    const name = screen.getByDisplayValue("Nombre u1");
    fireEvent.change(bio, { target: { value: "A medio escribir" } });
    fireEvent.change(name, { target: { value: "Otro nombre" } });

    mocks.auth = authFor("u1", "Nombre del servidor");
    rerender(<ProfilePage />);
    await Promise.resolve();

    expect(authApi.getMyProfile).toHaveBeenCalledTimes(1);
    expect(bio).toHaveValue("A medio escribir");
    expect(name).toHaveValue("Otro nombre");
  });

  it("espera a que termine la carga de la sesión", async () => {
    mocks.auth = { ...authFor("u1"), me: null, loading: true };
    const { rerender } = render(<ProfilePage />);
    expect(authApi.getMyProfile).not.toHaveBeenCalled();
    mocks.auth = authFor("u1");
    rerender(<ProfilePage />);
    expect(await screen.findByDisplayValue("Biografía u1")).toBeInTheDocument();
  });

  it("si falla la carga no deja guardar hasta que el reintento la completa", async () => {
    vi.mocked(authApi.getMyProfile)
      .mockRejectedValueOnce(new Error("sin red"))
      .mockResolvedValueOnce(profileFor("u1"));
    render(<ProfilePage />);
    const saveButtons = () => [
      screen.getByRole("button", { name: "GUARDAR NOMBRE VISIBLE" }),
      screen.getByRole("button", { name: "GUARDAR DESCRIPCIÓN" }),
      screen.getByRole("button", { name: "REEMPLAZAR" }),
      screen.getByRole("button", { name: "QUITAR" }),
    ];
    expect(await screen.findByRole("alert")).toHaveTextContent("No se pudo cargar tu perfil");
    for (const button of saveButtons()) expect(button).toBeDisabled();

    fireEvent.click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByDisplayValue("Biografía u1")).toBeEnabled();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    for (const button of saveButtons()) expect(button).toBeEnabled();

    fireEvent.click(screen.getByRole("button", { name: "GUARDAR NOMBRE VISIBLE" }));
    await waitFor(() =>
      expect(authApi.updateMyProfile).toHaveBeenCalledWith(
        expect.objectContaining({ bio: "Biografía u1" }),
      ),
    );
  });

  it("no deja guardar mientras el perfil se está cargando", () => {
    vi.mocked(authApi.getMyProfile).mockReturnValue(new Promise(() => {}));
    render(<ProfilePage />);
    expect(screen.getByRole("button", { name: "GUARDAR DESCRIPCIÓN" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "GUARDAR NOMBRE VISIBLE" })).toBeDisabled();
  });

  it("al cambiar de cuenta rellena los datos de la nueva y descarta los de la anterior", async () => {
    let respondOld!: (profile: ReturnType<typeof profileFor>) => void;
    vi.mocked(authApi.getMyProfile)
      .mockReturnValueOnce(new Promise((resolve) => (respondOld = resolve)))
      .mockResolvedValueOnce(profileFor("u2"));
    const { rerender } = render(<ProfilePage />);
    mocks.auth = authFor("u2");
    rerender(<ProfilePage />);
    const bio = await screen.findByDisplayValue("Biografía u2");
    respondOld(profileFor("u1"));
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(bio).toHaveValue("Biografía u2");
  });

  it("al quitar el avatar vuelve a verse el de Google", async () => {
    const { container } = render(<ProfilePage />);
    await waitFor(() => expect(avatar(container)).toBe("https://example.com/u1.png"));
    vi.mocked(authApi.getMyProfile).mockResolvedValue({ ...profileFor("u1"), avatar_url: null });
    fireEvent.click(screen.getByRole("button", { name: /quitar/i }));
    await waitFor(() => expect(avatar(container)).toBe("https://example.com/google.png"));
    expect(authApi.updateMyProfile).toHaveBeenCalledWith(
      expect.objectContaining({ avatar_url: null }),
    );
  });
});
