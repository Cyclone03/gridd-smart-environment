import { describe, expect, it, vi } from "vitest";
import { getApiBaseUrl, getWsBaseUrl } from "../src/requests/config";
import { ApiError, request } from "../src/requests/httpClient";
import { getAdminSession, loginAdmin } from "../src/services/adminSessionService";
import { mockApi } from "./helpers";

describe("configuration de l'API", () => {
  it("utilise la configuration d'exécution en priorité", () => {
    window.__GRIDD_CONFIG__ = { API_URL: "https://api.example.org/" };
    expect(getApiBaseUrl()).toBe("https://api.example.org");
    expect(getWsBaseUrl()).toBe("wss://api.example.org");
    window.__GRIDD_CONFIG__ = { API_URL: "https://api.example.org", WS_URL: "wss://ws.example.org" };
    expect(getWsBaseUrl()).toBe("wss://ws.example.org");
  });

  it("utilise la même origine par défaut", () => {
    expect(getApiBaseUrl()).toBe("");
    expect(getWsBaseUrl()).toBe(`ws://${window.location.host}`);
  });
});

describe("request", () => {
  it("préfixe l'URL et sérialise la requête, sans jeton", async () => {
    window.__GRIDD_CONFIG__ = { API_URL: "https://api.example.org" };
    const { fetchMock, requests } = mockApi(() => ({ body: { ok: true } }));
    const start = new Date("2026-10-27T12:00:00Z");

    await request("/api/x/", { method: "POST", query: { start, empty: "", skip: undefined, n: 3 }, body: { a: 1 } });

    expect(String(fetchMock.mock.calls[0][0])).toBe(
      "https://api.example.org/api/x/?start=2026-10-27T12%3A00%3A00.000Z&n=3",
    );
    expect(requests[0].headers).toEqual({ Accept: "application/json", "Content-Type": "application/json" });
    expect(requests[0].body).toEqual({ a: 1 });
  });

  it("transmet les cookies de session et le jeton CSRF lors de la connexion admin", async () => {
    const { fetchMock, requests } = mockApi(() => ({ body: {} }));
    document.cookie = "csrftoken=csrf-probe; path=/";
    expect(document.cookie).toContain("csrftoken=csrf-probe");

    try {
      await getAdminSession();
      await loginAdmin("admin", "test-password");

      expect(requests.map((item) => item.method)).toEqual(["GET", "POST"]);
      expect(fetchMock.mock.calls[0][1]?.credentials).toBe("include");
      expect(fetchMock.mock.calls[1][1]?.credentials).toBe("include");
      expect(fetchMock.mock.calls[1][1]?.headers).toMatchObject({
        "X-CSRFToken": "csrf-probe",
      });
    } finally {
      document.cookie = "csrftoken=; Max-Age=0; path=/";
    }
  });

  it("utilise le jeton CSRF renvoyé par l'API quand son cookie est illisible (autre sous-domaine)", async () => {
    window.__GRIDD_CONFIG__ = { API_URL: "https://api.example.org" };
    const { fetchMock } = mockApi((call) =>
      call.method === "GET"
        ? { body: { authenticated: false, is_admin: false, username: null, csrf_token: "jeton-initial" } }
        : { body: { authenticated: true, is_admin: true, username: "admin", csrf_token: "jeton-renouvele" } },
    );
    expect(document.cookie).not.toContain("csrftoken=");

    await getAdminSession();
    await loginAdmin("admin", "test-password");
    await request("/api/alarm-rules/", { method: "POST", body: {} });

    expect(fetchMock.mock.calls[1][1]?.headers).toMatchObject({ "X-CSRFToken": "jeton-initial" });
    expect(fetchMock.mock.calls[2][1]?.headers).toMatchObject({ "X-CSRFToken": "jeton-renouvele" });
  });

  it("normalise les erreurs de validation de l'API", async () => {
    mockApi(() => ({
      status: 400,
      body: { detail: "Certaines données sont invalides.", errors: { threshold: ["Trop haut.", "Vraiment."] } },
    }));
    const error = await request("/api/x/").catch((reason: unknown) => reason);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).status).toBe(400);
    expect((error as ApiError).message).toBe("Certaines données sont invalides.");
    expect((error as ApiError).fieldErrors).toEqual({ threshold: "Trop haut. Vraiment." });
  });

  it("donne un message explicite pour les erreurs réseau et serveur", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    await expect(request("/api/x/")).rejects.toMatchObject({ kind: "network" });
    mockApi(() => ({ status: 500, body: {} }));
    await expect(request("/api/x/")).rejects.toThrow(/serveur GRIDD/);
  });

  it("interrompt une requête trop longue", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(
        (_url: string, init: RequestInit) =>
          new Promise((_resolve, reject) =>
            init.signal!.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError"))),
          ),
      ),
    );
    await expect(request("/api/x/", { timeoutMs: 10 })).rejects.toMatchObject({ kind: "timeout" });
  });
});
