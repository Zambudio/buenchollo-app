/** Arranque de sesión con el cliente real de Supabase y la red simulada: el
 *  orden de los eventos de sesión es justo lo que se quiere comprobar. */
import { QueryClient, QueryClientProvider, useQuery } from "@tanstack/react-query";
import { act, render, screen, waitFor } from "@testing-library/react";
import { createClient, type SupabaseClient } from "@supabase/supabase-js";
import { StrictMode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AuthProvider, useAuth } from "./useAuth";

const holder = vi.hoisted(() => ({ client: null as unknown }));
vi.mock("@/integrations/supabase/client", () => ({
  get supabase() {
    return holder.client;
  },
}));

const SUPABASE_URL = "http://supabase.test";
let storageKey = "";
let testNumber = 0;
let client: SupabaseClient | null;
let queryClient: QueryClient;
let auth: ReturnType<typeof useAuth>;
let renders: { userId: string | null; meId: string | null; isAdmin: boolean; loading: boolean }[];
let meHandler: (userId: string) => Promise<Response> | Response;
let calls: string[];

const base64 = (value: object) =>
  btoa(JSON.stringify(value)).replace(/=/g, "").replace(/\+/g, "-").replace(/\//g, "_");

function buildUser(id: string, metadata: Record<string, unknown> = {}) {
  return {
    id,
    aud: "authenticated",
    email: `${id}@example.com`,
    app_metadata: { provider: "email" },
    user_metadata: metadata,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
  };
}

function buildSession(id: string, metadata: Record<string, unknown> = {}) {
  const expiresAt = Math.floor(Date.now() / 1000) + 3600;
  return {
    access_token: `${base64({ alg: "HS256", typ: "JWT" })}.${base64({ sub: id, exp: expiresAt })}.c2ln`,
    refresh_token: `refresh-${id}`,
    token_type: "bearer",
    expires_in: 3600,
    expires_at: expiresAt,
    user: buildUser(id, metadata),
  };
}

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });

const meBody = (id: string, isAdmin = true) => ({
  user_id: id,
  email: `${id}@example.com`,
  roles: isAdmin ? ["admin"] : ["user"],
  is_admin: isAdmin,
  has_profile: true,
  needs_onboarding: false,
  display_name: id,
  avatar_url: null,
  username: null,
});

function userIdFromToken(init?: RequestInit): string {
  const token = new Headers(init?.headers).get("Authorization")!.split(".")[1]!;
  return JSON.parse(atob(token.replace(/-/g, "+").replace(/_/g, "/"))).sub;
}

const count = (path: string) => calls.filter((call) => call === path).length;

function storeSession(id: string, metadata?: Record<string, unknown>) {
  localStorage.setItem(storageKey, JSON.stringify(buildSession(id, metadata)));
}

function startClient(flowType: "implicit" | "pkce" = "implicit") {
  client = createClient(SUPABASE_URL, "clave-publica", {
    auth: { storageKey, storage: localStorage, flowType },
  });
  holder.client = client;
  return client;
}

function Probe() {
  auth = useAuth();
  renders.push({
    userId: auth.user?.id ?? null,
    meId: auth.me?.user_id ?? null,
    isAdmin: auth.isAdmin,
    loading: auth.loading,
  });
  return <div data-testid="loading">{String(auth.loading)}</div>;
}

function mount(children: React.ReactNode = null) {
  if (!client) startClient();
  return render(
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <Probe />
        {children}
      </AuthProvider>
    </QueryClientProvider>,
  );
}

const ready = () => waitFor(() => expect(auth.loading).toBe(false));
/** Deja pasar los eventos y peticiones que ya estén en marcha. */
const settle = () => act(() => new Promise<void>((resolve) => setTimeout(resolve, 50)));
const returnToTab = async () => {
  window.dispatchEvent(new Event("visibilitychange"));
  await settle();
};

beforeEach(() => {
  localStorage.clear();
  window.history.replaceState(null, "", "/");
  storageKey = `sb-prueba-${++testNumber}`;
  client = null;
  calls = [];
  renders = [];
  meHandler = (id) => json(meBody(id));
  queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(String(input));
      if (url.origin === SUPABASE_URL) {
        const grant = url.searchParams.get("grant_type");
        if (url.pathname.endsWith("/user")) return json(buildUser(userIdFromToken(init)));
        if (url.pathname.endsWith("/logout")) return new Response(null, { status: 204 });
        if (grant === "password") return json(buildSession(JSON.parse(String(init?.body)).email));
        if (grant === "refresh_token")
          return json(buildSession(JSON.parse(String(init?.body)).refresh_token.slice(8)));
        if (grant === "pkce") return json(buildSession("google"));
        throw new Error(`Petición inesperada: ${url}`);
      }
      calls.push(url.pathname);
      // La red tarda algo: los eventos seguidos llegan con la petición en marcha.
      await new Promise((resolve) => setTimeout(resolve, 10));
      if (url.pathname === "/v1/auth/me") return meHandler(userIdFromToken(init));
      return json({ success: true, sent: true });
    }),
  );
});

afterEach(async () => {
  await client!.auth.stopAutoRefresh();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const signIn = (id: string) =>
  act(async () => {
    await client!.auth.signInWithPassword({ email: id, password: "x" });
  });

describe("arranque", () => {
  it("sin sesión termina la carga sin llamar a la API", async () => {
    mount();
    expect(auth.loading).toBe(true);
    await ready();
    await settle();
    expect(auth).toMatchObject({ user: null, session: null, me: null, isAdmin: false });
    expect(calls).toEqual([]);
  });

  it("con sesión guardada pide /auth/me y la bienvenida una sola vez", async () => {
    storeSession("u1");
    mount();
    await ready();
    await settle();
    expect(auth.user?.id).toBe("u1");
    expect(auth.isAdmin).toBe(true);
    expect(count("/v1/auth/me")).toBe(1);
    expect(count("/v1/auth/welcome")).toBe(1);
    // El panel expulsa a quien no es admin en cuanto acaba la carga.
    expect(renders.filter((r) => !r.loading).every((r) => r.isAdmin)).toBe(true);
  });

  it("al entrar con correo y contraseña pide la bienvenida una sola vez", async () => {
    mount();
    await ready();
    await signIn("u1");
    await settle();
    expect(auth.me?.user_id).toBe("u1");
    expect(count("/v1/auth/me")).toBe(1);
    expect(count("/v1/auth/welcome")).toBe(1);
  });

  it("no pide la bienvenida si ya consta enviada", async () => {
    storeSession("u1", { welcome_email_sent_at: "2026-01-01T00:00:00Z" });
    mount();
    await ready();
    await settle();
    expect(count("/v1/auth/welcome")).toBe(0);
  });

  it("aguanta el doble montaje de StrictMode", async () => {
    storeSession("u1");
    startClient();
    render(
      <StrictMode>
        <QueryClientProvider client={queryClient}>
          <AuthProvider>
            <Probe />
          </AuthProvider>
        </QueryClientProvider>
      </StrictMode>,
    );
    await ready();
    await settle();
    expect(auth.isAdmin).toBe(true);
    expect(count("/v1/auth/me")).toBe(1);
  });

  it.each([
    ["vuelta de Google", ""],
    ["enlace de confirmación", "&type=signup"],
  ])("%s con la sesión en el hash", async (_name, extra) => {
    const { access_token, refresh_token } = buildSession("google");
    window.history.replaceState(
      null,
      "",
      `/login#access_token=${access_token}&refresh_token=${refresh_token}&expires_in=3600&token_type=bearer${extra}`,
    );
    mount();
    await ready();
    await settle();
    expect(auth.user?.id).toBe("google");
    expect(auth.me?.user_id).toBe("google");
    expect(count("/v1/auth/me")).toBe(1);
    expect(count("/v1/auth/welcome")).toBe(1);
  });

  it("vuelta de Google con code en la URL", async () => {
    localStorage.setItem(`${storageKey}-code-verifier`, JSON.stringify("verificador"));
    window.history.replaceState(null, "", "/login?code=abc");
    startClient("pkce");
    mount();
    await ready();
    await settle();
    expect(auth.user?.id).toBe("google");
    expect(count("/v1/auth/me")).toBe(1);
  });

  it("un enlace caducado termina la carga sin sesión", async () => {
    window.history.replaceState(
      null,
      "",
      "/login#error=access_denied&error_code=otp_expired&error_description=caducado",
    );
    mount();
    await ready();
    expect(auth.user).toBeNull();
  });

  it("recuperar contraseña manda a la página de cambio", async () => {
    const { access_token, refresh_token } = buildSession("u1");
    const hash = `#access_token=${access_token}&refresh_token=${refresh_token}&expires_in=3600&token_type=bearer&type=recovery`;
    const location = { href: `http://localhost/${hash}`, pathname: "/", search: "", hash };
    vi.stubGlobal("location", location);
    mount();
    await waitFor(() => expect(location.href).toBe("/restablecer-password"));
    await ready();
    expect(auth.user?.id).toBe("u1");
  });

  it("recuperar contraseña no recarga si ya está en la página de cambio", async () => {
    const { access_token, refresh_token } = buildSession("u1");
    const hash = `#access_token=${access_token}&refresh_token=${refresh_token}&expires_in=3600&token_type=bearer&type=recovery`;
    const href = `http://localhost/restablecer-password${hash}`;
    const location = { href, pathname: "/restablecer-password", search: "", hash };
    vi.stubGlobal("location", location);
    mount();
    await ready();
    await settle();
    expect(auth.user?.id).toBe("u1");
    expect(location.href).toBe(href);
  });

  it("si /auth/me falla en la primera carga, termina sin permisos", async () => {
    storeSession("u1");
    meHandler = () => json({ detail: "error" }, 503);
    mount();
    await ready();
    expect(auth.user?.id).toBe("u1");
    expect(auth.isAdmin).toBe(false);
  });

  it("si el evento inicial no llega, la carga acaba igualmente", async () => {
    vi.useFakeTimers();
    const { auth: supabaseAuth } = startClient();
    vi.spyOn(supabaseAuth, "onAuthStateChange").mockReturnValue({
      data: { subscription: { id: "x", callback: () => {}, unsubscribe: () => {} } },
    });
    vi.spyOn(supabaseAuth, "getSession").mockReturnValue(new Promise(() => {}));
    mount();
    await act(() => vi.advanceTimersByTimeAsync(20_000));
    expect(auth.loading).toBe(false);
    expect(auth.user).toBeNull();
  });

  it("si /auth/me no responde, la carga acaba y la respuesta tardía se aplica", async () => {
    vi.useFakeTimers();
    storeSession("u1");
    let respond!: (response: Response) => void;
    meHandler = () => new Promise((resolve) => (respond = resolve));
    mount();
    await act(() => vi.advanceTimersByTimeAsync(1_000));
    expect(auth.loading).toBe(true);
    await act(() => vi.advanceTimersByTimeAsync(20_000));
    expect(auth.loading).toBe(false);
    await act(async () => {
      respond(json(meBody("u1")));
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(auth.isAdmin).toBe(true);
  });
});

describe("volver a la pestaña", () => {
  it.each([
    ["la API falla", () => json({ detail: "error" }, 503)],
    ["no hay red", () => Promise.reject(new TypeError("Failed to fetch"))],
  ])("conserva los permisos si %s", async (_name, handler) => {
    storeSession("u1");
    mount();
    await ready();
    await settle();
    const before = { user: auth.user, me: auth.me };
    meHandler = handler;
    renders = [];
    await returnToTab();
    expect(count("/v1/auth/me")).toBe(2);
    expect(auth.user).toBe(before.user);
    expect(auth.me).toBe(before.me);
    expect(renders.every((r) => r.isAdmin && !r.loading)).toBe(true);
  });

  it.each([401, 403])("retira los permisos si la API responde %i", async (status) => {
    storeSession("u1");
    mount();
    await ready();
    await settle();
    meHandler = () => json({ detail: "no" }, status);
    await returnToTab();
    expect(auth.me).toBeNull();
    expect(auth.isAdmin).toBe(false);
  });

  it("retira el panel si el usuario ha dejado de ser admin", async () => {
    storeSession("u1");
    mount();
    await ready();
    await settle();
    meHandler = (id) => json(meBody(id, false));
    await returnToTab();
    expect(auth.isAdmin).toBe(false);
  });

  it("no cambia user ni me ni repite la bienvenida si son los mismos datos", async () => {
    storeSession("u1");
    mount();
    await ready();
    await settle();
    const before = { user: auth.user, me: auth.me };
    await returnToTab();
    expect(count("/v1/auth/me")).toBe(2);
    expect(auth.user).toBe(before.user);
    expect(auth.me).toBe(before.me);
    expect(count("/v1/auth/welcome")).toBe(1);
  });

  it("sí actualiza user si cambian sus metadatos", async () => {
    storeSession("u1");
    mount();
    await ready();
    storeSession("u1", { display_name: "Nuevo" });
    await returnToTab();
    expect(auth.user?.user_metadata.display_name).toBe("Nuevo");
  });
});

describe("cambio de cuenta", () => {
  function Notifications() {
    const { user } = useAuth();
    const { data } = useQuery({
      queryKey: ["notifications", "list"],
      queryFn: async () => `avisos de ${user?.id}`,
      enabled: !!user,
      staleTime: 30_000,
    });
    return <div data-testid="notifications">{data ?? "vacío"}</div>;
  }

  it("cerrar sesión limpia el usuario y la caché", async () => {
    storeSession("u1");
    mount(<Notifications />);
    await ready();
    await waitFor(() =>
      expect(screen.getByTestId("notifications")).toHaveTextContent("avisos de u1"),
    );
    await act(() => auth.signOut());
    expect(auth).toMatchObject({ user: null, session: null, me: null, isAdmin: false });
    expect(auth.loading).toBe(false);
    expect(screen.getByTestId("notifications")).toHaveTextContent("vacío");
  });

  it("al entrar otra cuenta no se ven datos ni permisos de la anterior", async () => {
    storeSession("u1");
    mount(<Notifications />);
    await ready();
    await settle();
    await act(() => auth.signOut());
    meHandler = (id) => json(meBody(id, false));
    await signIn("u2");
    await waitFor(() => expect(auth.me?.user_id).toBe("u2"));
    expect(screen.getByTestId("notifications")).toHaveTextContent("avisos de u2");
    expect(auth.isAdmin).toBe(false);
  });

  it("al entrar otra cuenta se vacía lo que una respuesta tardía guardó tras salir", async () => {
    storeSession("u1");
    mount();
    await ready();
    await settle();
    await act(() => auth.signOut());
    queryClient.setQueryData(["notifications", "list"], "avisos de u1");
    await signIn("u2");
    await waitFor(() => expect(auth.me?.user_id).toBe("u2"));
    expect(queryClient.getQueryData(["notifications", "list"])).toBeUndefined();
  });

  it("cambio directo de cuenta: descarta la respuesta tardía de la anterior", async () => {
    storeSession("u1");
    let respondOld!: (response: Response) => void;
    meHandler = (id) =>
      id === "u1" ? new Promise((resolve) => (respondOld = resolve)) : json(meBody(id, false));
    mount();
    await waitFor(() => expect(count("/v1/auth/me")).toBe(1));
    await signIn("u2");
    await waitFor(() => expect(auth.me?.user_id).toBe("u2"));
    respondOld(json(meBody("u1")));
    await settle();
    expect(auth.me?.user_id).toBe("u2");
    expect(auth.isAdmin).toBe(false);
    // Nunca se mezclan los datos de una cuenta con los de la otra.
    expect(renders.every((r) => r.meId === null || r.meId === r.userId)).toBe(true);
  });

  it("no vacía la caché en la primera carga, al iniciar sesión ni al renovar el token", async () => {
    const clear = vi.spyOn(queryClient, "clear");
    queryClient.setQueryData(["deals"], "chollos");
    mount();
    await ready();
    await signIn("u1");
    await waitFor(() => expect(auth.me?.user_id).toBe("u1"));
    const { user } = auth;
    await act(async () => {
      await client!.auth.refreshSession();
    });
    await settle();
    await returnToTab();
    expect(auth.user).toBe(user);
    expect(clear).not.toHaveBeenCalled();
    expect(queryClient.getQueryData(["deals"])).toBe("chollos");
  });
});

describe("refreshMe", () => {
  it("vuelve a pedir los datos aunque haya otra carga en marcha", async () => {
    storeSession("u1");
    let respondOld!: (response: Response) => void;
    meHandler = () => new Promise((resolve) => (respondOld = resolve));
    mount();
    await waitFor(() => expect(count("/v1/auth/me")).toBe(1));
    meHandler = (id) => json({ ...meBody(id), display_name: "Nuevo" });
    await act(() => auth.refreshMe());
    expect(auth.me?.display_name).toBe("Nuevo");
    respondOld(json(meBody("u1")));
    await settle();
    expect(auth.me?.display_name).toBe("Nuevo");
  });
});
