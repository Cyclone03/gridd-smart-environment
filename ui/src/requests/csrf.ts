import { buildApiUrl } from "./config";

export async function initializeCsrf(): Promise<void> {
  const response = await fetch(buildApiUrl("/csrf/"), {
    method: "GET",
    credentials: "include",
    headers: {
      Accept: "application/json",
    },
  });

  if (!response.ok) {
    throw new Error("Impossible d'initialiser la protection CSRF.");
  }
}