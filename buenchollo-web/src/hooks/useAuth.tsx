import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  ReactNode,
} from "react";
import { useQueryClient } from "@tanstack/react-query";
import { supabase } from "@/integrations/supabase/client";
import type { Session, User } from "@supabase/supabase-js";
import { authApi, type MeResponse } from "@/services/api/auth";
import { ApiError } from "@/services/api/client";

// Red de seguridad: si Supabase no emite el evento inicial o la API no
// responde, la web no se queda en «cargando». Mayor que el tope de 15 s de
// las peticiones a la API.
const MAX_LOADING_MS = 20_000;

/** Supabase entrega un `user` nuevo en cada evento, y al renovar el token solo
 *  cambian estas fechas: no cuentan como cambio de usuario. */
function sameUser(a: User, b: User): boolean {
  const comparable = (user: User) =>
    JSON.stringify({ ...user, updated_at: undefined, last_sign_in_at: undefined });
  return comparable(a) === comparable(b);
}

interface AuthContextValue {
  user: User | null;
  session: Session | null;
  me: MeResponse | null;
  isAdmin: boolean;
  loading: boolean;
  refreshMe: () => Promise<void>;
  signOut: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [session, setSession] = useState<Session | null>(null);
  const [user, setUser] = useState<User | null>(null);
  const [me, setMe] = useState<MeResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const isAdmin = me?.is_admin ?? false;

  const currentUser = useRef<User | null>(null);
  const cachedUserId = useRef<string | null>(null);
  const loadingUserId = useRef<string | null>(null);
  const welcomedUserId = useRef<string | null>(null);
  const lastRequest = useRef(0);
  const lastApplied = useRef(0);

  const loadMe = useCallback(async (nextUser: User) => {
    const request = ++lastRequest.current;
    // Una respuesta tardía no pisa a otra más nueva ni a la de otra cuenta.
    const isStale = () => request < lastApplied.current || currentUser.current?.id !== nextUser.id;

    try {
      const nextMe = await authApi.me();
      if (isStale()) return;
      lastApplied.current = request;
      setMe((prev) => (JSON.stringify(prev) === JSON.stringify(nextMe) ? prev : nextMe));

      // Disparar bienvenida oficial solo si no consta enviada y no es un usuario dummy de test
      const userMeta = nextUser.user_metadata as Record<string, unknown> | undefined;
      if (
        !userMeta?.welcome_email_sent_at &&
        !nextUser.id.startsWith("00000000-") &&
        welcomedUserId.current !== nextUser.id
      ) {
        const displayName =
          nextMe.display_name?.trim() ||
          (userMeta?.full_name as string | undefined) ||
          (userMeta?.name as string | undefined) ||
          (userMeta?.display_name as string | undefined) ||
          nextUser.email?.split("@")[0] ||
          "Chollero";
        welcomedUserId.current = nextUser.id;
        void authApi.sendWelcomeEmail(displayName).catch(() => {
          welcomedUserId.current = null;
        });
      }
    } catch (error) {
      // Un corte puntual no retira los permisos ya cargados: solo lo hace la
      // API al rechazar la sesión. Los de otra cuenta se vacían al cambiar.
      if (error instanceof ApiError && [401, 403].includes(error.status) && !isStale()) {
        lastApplied.current = request;
        setMe(null);
      }
    }
  }, []);

  const refreshMe = useCallback(async () => {
    if (currentUser.current) await loadMe(currentUser.current);
  }, [loadMe]);

  useEffect(() => {
    // Supabase emite siempre un evento inicial con la sesión guardada o la de
    // la URL, así que no hace falta pedirla aparte con getSession().
    const {
      data: { subscription },
    } = supabase.auth.onAuthStateChange((event, sess) => {
      const nextUser = sess?.user ?? null;
      const previousId = currentUser.current?.id;
      if (previousId !== nextUser?.id) {
        // Las claves de la caché no llevan el usuario: sin esto, la siguiente
        // cuenta vería los datos de la anterior. También al entrar otra: una
        // respuesta tardía pudo volver a guardarlos después de salir.
        const cachedId = cachedUserId.current;
        if (previousId || (cachedId && nextUser && cachedId !== nextUser.id)) queryClient.clear();
        if (nextUser) cachedUserId.current = nextUser.id;
        setMe(null);
      }
      currentUser.current = nextUser;
      setSession(sess);
      setUser((prev) => (prev && nextUser && sameUser(prev, nextUser) ? prev : nextUser));

      if (event === "PASSWORD_RECOVERY") {
        if (
          typeof window !== "undefined" &&
          !window.location.pathname.includes("restablecer-password")
        ) {
          window.location.href = "/restablecer-password";
        }
      }

      if (!nextUser) {
        loadingUserId.current = null;
        setLoading(false);
        return;
      }
      // Al arrancar llegan varios eventos seguidos de la misma cuenta.
      if (loadingUserId.current === nextUser.id) return;
      loadingUserId.current = nextUser.id;
      // Diferido: el cliente HTTP pide la sesión a Supabase, que sigue
      // bloqueada mientras se ejecuta este callback.
      setTimeout(() => {
        void loadMe(nextUser).finally(() => {
          if (loadingUserId.current !== nextUser.id) return;
          loadingUserId.current = null;
          setLoading(false);
        });
      }, 0);
    });
    const timeout = setTimeout(() => setLoading(false), MAX_LOADING_MS);

    return () => {
      clearTimeout(timeout);
      subscription.unsubscribe();
    };
  }, [loadMe, queryClient]);

  const signOut = async () => {
    await supabase.auth.signOut();
  };

  return (
    <AuthContext.Provider value={{ user, session, me, isAdmin, loading, refreshMe, signOut }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
