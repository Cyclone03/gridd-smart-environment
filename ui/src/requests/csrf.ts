import { request, setCsrfToken } from "./httpClient";

/**
 * Dépose le cookie CSRF de l'API et mémorise le jeton renvoyé dans le corps
 * (indispensable quand l'API est sur un autre sous-domaine que le frontend).
 * Passe par /api/ pour être relayé par le proxy Vite et les reverse proxys.
 */
export async function initializeCsrf(): Promise<void> {
  const body = await request<{ csrf_token?: string }>("/api/csrf/");
  setCsrfToken(body.csrf_token);
}
