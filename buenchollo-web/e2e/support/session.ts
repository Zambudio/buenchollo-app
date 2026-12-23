import type { Page } from "@playwright/test";

/** Guarda la sesión donde la busca el cliente de Supabase. La página debe tener ya
 *  una URL de la web. No importa módulos de `/src`, que solo existen en desarrollo,
 *  así que sirve también para la compilación de producción. */
export async function seedSession(page: Page, supabaseUrl: string, accessToken: string) {
  const payload = JSON.parse(Buffer.from(accessToken.split(".")[1], "base64url").toString());
  const session = {
    access_token: accessToken,
    refresh_token: "test-refresh-token",
    token_type: "bearer",
    expires_in: 3600,
    expires_at: payload.exp,
    user: {
      id: payload.sub,
      aud: "authenticated",
      role: "authenticated",
      email: payload.email ?? "user@example.com",
      app_metadata: {},
      user_metadata: {},
      identities: [],
      created_at: "2026-01-01T00:00:00Z",
    },
  };
  const key = `sb-${new URL(supabaseUrl).hostname.split(".")[0]}-auth-token`;
  await page.evaluate(([k, value]) => localStorage.setItem(k, value), [
    key,
    JSON.stringify(session),
  ] as const);
}
