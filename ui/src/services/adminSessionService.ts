import { request, setCsrfToken } from "../requests/httpClient";

export interface AdminSession {
  authenticated: boolean;
  is_admin: boolean;
  username: string | null;
  /** Jeton CSRF courant (renouvelé par Django à la connexion). */
  csrf_token?: string;
}

function remember(session: AdminSession): AdminSession {
  setCsrfToken(session.csrf_token);
  return session;
}

export async function getAdminSession(signal?: AbortSignal) {
  return remember(await request<AdminSession>("/api/alarm-admin/session/", { signal }));
}

export async function loginAdmin(username: string, password: string) {
  return remember(
    await request<AdminSession>("/api/alarm-admin/session/", {
      method: "POST",
      body: { username, password },
    }),
  );
}

export function logoutAdmin() {
  return request<void>("/api/alarm-admin/session/", { method: "DELETE" });
}
