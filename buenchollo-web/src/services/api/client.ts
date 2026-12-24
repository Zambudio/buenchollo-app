import { supabase } from "@/integrations/supabase/client";

// Toda la API de negocio cuelga de /v1/. Los servicios de este directorio
// declaran rutas sin prefijo (ej. "/deals/latest") y el cliente añade /v1
// aquí. El único endpoint que NO va versionado es /health (infraestructura),
// pero el frontend no lo llama.
const API_BASE = import.meta.env.VITE_API_URL || "http://localhost:8000";
const API_URL = `${API_BASE}/v1`;

interface ApiErrorDetail {
  loc: (string | number)[];
  msg: string;
}

function isValidationError(detail: unknown): detail is ApiErrorDetail[] {
  return (
    Array.isArray(detail) &&
    detail.every((d) => d !== null && typeof d === "object" && "loc" in d && "msg" in d)
  );
}

/** Error de la API con status HTTP y body parseado adjuntos.
 *
 *  Mantiene `.message` legible para el código que usa `errorMessage(e, fallback)`
 *  pero permite a los callers introspeccionar `.status` y `.data` cuando
 *  necesitan reaccionar a códigos concretos (p. ej. 409 con
 *  `code: "DUPLICATE_DEAL"` que dispara el diálogo de chollo duplicado).
 */
export class ApiError extends Error {
  status: number;
  data: Record<string, unknown> | null;

  constructor(status: number, message: string, data: Record<string, unknown> | null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.data = data;
  }
}

async function buildApiError(response: Response): Promise<ApiError> {
  const fallback = `API Error: ${response.status} ${response.statusText}`;
  try {
    const raw = (await response.json()) as Record<string, unknown> | null;
    const detail = raw?.detail;
    let message = fallback;
    if (typeof detail === "string") message = detail;
    else if (isValidationError(detail))
      message = detail.map((d) => `${d.loc.join(".")}: ${d.msg}`).join(", ");
    else if (detail != null) message = JSON.stringify(detail);
    return new ApiError(response.status, message, raw);
  } catch {
    return new ApiError(response.status, fallback, null);
  }
}

// Timeout por defecto para toda petición a la API. Evita spinners infinitos
// si el backend (NAS) no responde; se puede sobrescribir pasando `signal`
// en las options (p. ej. para uploads largos).
const DEFAULT_TIMEOUT_MS = 15_000;
const UPLOAD_TIMEOUT_MS = 60_000;

async function fetchWithAuth<T>(endpoint: string, options: RequestInit = {}): Promise<T> {
  const url = `${API_URL}${endpoint}`;

  // En el servidor no hay sesión, y crear ahí el cliente de Supabase dejaría
  // su temporizador de renovación en marcha.
  const session =
    typeof window === "undefined" ? null : (await supabase.auth.getSession()).data.session;

  // Con FormData el navegador fija multipart/form-data con su boundary;
  // forzar application/json rompería la subida.
  const isFormData = typeof FormData !== "undefined" && options.body instanceof FormData;
  const headers: Record<string, string> = {
    ...(isFormData ? {} : { "Content-Type": "application/json" }),
    ...(options.headers as Record<string, string>),
  };

  if (session?.access_token) {
    headers["Authorization"] = `Bearer ${session.access_token}`;
  }

  const response = await fetch(url, {
    signal: AbortSignal.timeout(DEFAULT_TIMEOUT_MS),
    // La API es siempre datos vivos: el navegador no debe servirlos de su
    // caché HTTP aunque alguna capa intermedia (Cloudflare) devuelva
    // cabeceras cacheables por error (ver docs/guides/Cloudflare.md § T9).
    cache: "no-store",
    ...options,
    headers,
  });

  if (!response.ok) {
    throw await buildApiError(response);
  }

  const text = await response.text();
  if (!text) return undefined as T;
  return JSON.parse(text) as T;
}

export const apiClient = {
  get: <T>(endpoint: string, options?: RequestInit): Promise<T> =>
    fetchWithAuth<T>(endpoint, options),

  post: <T, B = unknown>(endpoint: string, data: B, options?: RequestInit): Promise<T> =>
    fetchWithAuth<T>(endpoint, {
      ...options,
      method: "POST",
      body: JSON.stringify(data),
    }),

  put: <T, B = unknown>(endpoint: string, data: B, options?: RequestInit): Promise<T> =>
    fetchWithAuth<T>(endpoint, {
      ...options,
      method: "PUT",
      body: JSON.stringify(data),
    }),

  patch: <T, B = unknown>(endpoint: string, data: B, options?: RequestInit): Promise<T> =>
    fetchWithAuth<T>(endpoint, {
      ...options,
      method: "PATCH",
      body: JSON.stringify(data),
    }),

  /** POST multipart. Timeout de 60 s salvo que el caller pase su propio `signal`. */
  upload: <T>(endpoint: string, formData: FormData, options?: RequestInit): Promise<T> =>
    fetchWithAuth<T>(endpoint, {
      ...options,
      signal: options?.signal ?? AbortSignal.timeout(UPLOAD_TIMEOUT_MS),
      method: "POST",
      body: formData,
    }),

  delete: <T = void>(endpoint: string, options?: RequestInit): Promise<T> =>
    fetchWithAuth<T>(endpoint, { ...options, method: "DELETE" }),
};
