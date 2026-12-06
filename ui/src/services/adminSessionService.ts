import { request } from "../requests/httpClient";

export interface AdminSession {
  authenticated: boolean;
  is_admin: boolean;
  username: string | null;
}

export function getAdminSession(signal?: AbortSignal) {
  return request<AdminSession>("/api/alarm-admin/session/", { signal });
}

export function loginAdmin(username: string, password: string) {
  return request<AdminSession>("/api/alarm-admin/session/", {
    method: "POST",
    body: { username, password },
  });
}

export function logoutAdmin() {
  return request<void>("/api/alarm-admin/session/", { method: "DELETE" });
}
