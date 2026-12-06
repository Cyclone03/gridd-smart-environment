/**
 * Outils de test : faux backend (fetch simulé pour l'API REST, WebSocket
 * simulé pour le temps réel) et rendu de l'application complète sur une
 * route donnée, avec les vrais services et stores.
 */
import { render } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { vi } from "vitest";
import type { AlarmMetadata, AlarmRule } from "../src/resources/alarmRule";
import type { Alert } from "../src/resources/alert";
import type { ClimatePrediction } from "../src/resources/climatePrediction";
import type { WeatherSnapshot } from "../src/resources/weatherSnapshot";
import type { Observation } from "../src/resources/observation";
import type { Zone } from "../src/resources/zone";
import type { ZoneHistory } from "../src/resources/history";
import type { DashboardSnapshot } from "../src/resources/realtime";
import { routes } from "../src/routes";
import { DashboardProvider } from "../src/stores/dashboardStore";

export interface RecordedRequest {
  method: string;
  path: string;
  query: URLSearchParams;
  body: unknown;
  headers: Record<string, string>;
}

type Handler = (request: RecordedRequest) => { status?: number; body?: unknown } | undefined;

/** Installe un faux `fetch` : chaque requête est enregistrée puis routée. */
export function mockApi(handler: Handler) {
  const requests: RecordedRequest[] = [];
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), "http://localhost");
    const request: RecordedRequest = {
      method: init?.method ?? "GET",
      path: url.pathname,
      query: url.searchParams,
      body: init?.body ? JSON.parse(String(init.body)) : undefined,
      headers: (init?.headers ?? {}) as Record<string, string>,
    };
    requests.push(request);
    const result = handler(request) ?? { status: 404, body: { detail: "Introuvable (test)." } };
    const status = result.status ?? 200;
    const body = "body" in result ? result.body : {};
    return new Response(status === 204 ? null : JSON.stringify(body), {
      status,
      headers: { "Content-Type": "application/json" },
    });
  });
  vi.stubGlobal("fetch", fetchMock);
  return { requests, fetchMock };
}

export const zones: Zone[] = [
  {
    id: 1,
    name: "Salle de réunion",
    code: "meeting-room",
    zone_type: "meeting_room",
    description: "",
    active: true,
    metrics: ["temperature", "humidity", "sound_level"],
    threshold_profile: null,
  },
  {
    id: 2,
    name: "Laboratoire GRIDD",
    code: "gridd",
    zone_type: "lab",
    description: "",
    active: true,
    metrics: ["occupancy"],
    threshold_profile: null,
  },
];

/** Mesures reçues il y a une minute (donc « à jour »). */
const RECENT = new Date(Date.now() - 60_000).toISOString();

export const observations: Observation[] = [
  {
    id: 10,
    zone: 1,
    zone_code: "meeting-room",
    zone_name: "Salle de réunion",
    sensor: 1,
    sensor_node_id: "env-1",
    type: "temperature",
    value: 22.4,
    unit: "C",
    observed_at: RECENT,
    received_at: RECENT,
    quality_status: "normal",
    quality_reason: "",
  },
  {
    id: 11,
    zone: 2,
    zone_code: "gridd",
    zone_name: "Laboratoire GRIDD",
    sensor: 2,
    sensor_node_id: "gridd-occupancy",
    type: "occupancy",
    value: 6,
    unit: "person",
    observed_at: RECENT,
    received_at: RECENT,
    quality_status: "normal",
    quality_reason: "",
  },
];

export function climatePrediction(overrides: Partial<ClimatePrediction> = {}): ClimatePrediction {
  return {
    prediction_id: 17,
    prediction_event_id: "4b9ab2a9-98a8-47d1-92d0-b794957ca4a7",
    zone_code: "meeting-room",
    generated_at: new Date(Date.now() - 60_000).toISOString(),
    target_at: new Date(Date.now() + 59 * 60_000).toISOString(),
    predicted_temperature_c: 23.8,
    predicted_humidity_percent: 48.2,
    model_version: "zone-model-v1",
    prediction_mode: "experimental",
    ...overrides,
  };
}

export function weatherSnapshot(overrides: Partial<WeatherSnapshot> = {}): WeatherSnapshot {
  const generated = new Date(Date.now() - 30_000);
  const current = new Date(Date.now() - 10_000);
  const forecast = new Date(Date.now() + 60 * 60_000);
  return {
    weather_snapshot_id: 1,
    weather_snapshot_event_id: "88b8053b-634b-4a43-92b0-c22bed310001",
    generated_at: generated.toISOString(),
    provider: "open-meteo",
    current_at: current.toISOString(),
    current_temperature_c: 19.2,
    current_relative_humidity_percent: 55.4,
    forecast_h1_at: forecast.toISOString(),
    forecast_h1_temperature_c: 20.1,
    forecast_h1_relative_humidity_percent: 58.2,
    ...overrides,
  };
}

/**
 * Historique de `points` créneaux de 5 min se terminant maintenant (dans la
 * fenêtre des périodes glissantes, comme ce que renvoie l'API).
 */
export function history(points: number, overrides: Partial<ZoneHistory> = {}): ZoneHistory {
  const first = Math.floor(Date.now() / 300_000) * 300_000 - points * 300_000;
  return {
    zone_code: "meeting-room",
    type: "temperature",
    start: new Date(first).toISOString(),
    end: new Date().toISOString(),
    timezone: "America/Toronto",
    hours: 12,
    date: null,
    bucket_minutes: 5,
    unit: "°C",
    points: Array.from({ length: points }, (_, index) => ({
      time: new Date(first + index * 300_000).toISOString(),
      average: 21 + index / 10,
      minimum: 21,
      maximum: 22,
      count: 3,
      suspicious_count: 0,
    })),
    statistics: { minimum: 21, maximum: 23, average: 22, count: points * 3, trend: points > 1 ? "rising" : "stable" },
    ...overrides,
  };
}

export const metadata: AlarmMetadata = {
  metrics: [
    {
      key: "temperature",
      label: "Température",
      unit: "°C",
      integer: false,
      min: 15,
      max: 30,
      operators: ["outside_range"],
    },
    {
      key: "humidity",
      label: "Humidité",
      unit: "%",
      integer: false,
      min: 30,
      max: 60,
      operators: ["outside_range"],
    },
    {
      key: "occupancy",
      label: "Occupation",
      unit: "personnes",
      integer: true,
      min: 0,
      max: 46,
      operators: ["outside_range"],
    },
  ],
  operators: [
    { key: "outside_range", label: "En dehors de la plage", symbol: null, range: true },
  ],
  severities: [
    { key: "info", label: "Info" },
    { key: "warning", label: "Attention" },
    { key: "critical", label: "Critique" },
  ],
  max_duration_seconds: 86400,
};

export function rule(overrides: Partial<AlarmRule> = {}): AlarmRule {
  return {
    id: 7,
    name: "Trop chaud",
    description: "",
    zone: "meeting-room",
    zone_name: "Salle de réunion",
    metric: "temperature",
    operator: "outside_range",
    threshold: 28,
    threshold_high: 29,
    unit: "°C",
    condition_label: "hors de [28 ; 29] °C",
    enabled: true,
    severity: "warning",
    min_duration_seconds: 300,
    hysteresis: 0,
    active_alerts: 0,
    created_at: "2026-10-27T10:00:00Z",
    updated_at: "2026-10-27T10:00:00Z",
    created_by: "gestion",
    updated_by: "gestion",
    ...overrides,
  };
}

/**
 * Faux serveur WebSocket `/ws/dashboard/` : envoie l'instantané à chaque
 * connexion, répond aux actions et permet de pousser des messages.
 */
export function mockRealtime(snapshot: Partial<DashboardSnapshot> = {}) {
  const state: DashboardSnapshot = {
    zones,
    latest: observations,
    alerts: { active: [], history: [], history_days: 7 },
    ...snapshot,
  };
  const sockets: FakeWebSocket[] = [];
  const received: unknown[] = [];

  class FakeWebSocket {
    static readonly CONNECTING = 0;
    static readonly OPEN = 1;
    static readonly CLOSING = 2;
    static readonly CLOSED = 3;
    readyState = FakeWebSocket.CONNECTING;
    onopen: ((event: Event) => void) | null = null;
    onmessage: ((event: MessageEvent) => void) | null = null;
    onclose: ((event: CloseEvent) => void) | null = null;
    onerror: ((event: Event) => void) | null = null;

    constructor(readonly url: string) {
      sockets.push(this);
      setTimeout(() => this.open(), 0);
    }

    open() {
      if (this.readyState !== FakeWebSocket.CONNECTING) return;
      this.readyState = FakeWebSocket.OPEN;
      this.onopen?.(new Event("open"));
      this.emit({ event: "realtime.connected" });
      this.emit({ event: "dashboard.snapshot", data: state });
    }

    send(raw: string) {
      const message = JSON.parse(raw) as { action?: string };
      received.push(message);
      if (message.action === "snapshot") this.emit({ event: "dashboard.snapshot", data: state });
      if (message.action === "ping") this.emit({ event: "pong" });
    }

    close() {
      if (this.readyState === FakeWebSocket.CLOSED) return;
      this.readyState = FakeWebSocket.CLOSED;
      this.onclose?.(new CloseEvent("close"));
    }

    emit(message: unknown) {
      if (this.readyState === FakeWebSocket.OPEN)
        this.onmessage?.(new MessageEvent("message", { data: JSON.stringify(message) }));
    }
  }

  vi.stubGlobal("WebSocket", FakeWebSocket);
  return {
    sockets,
    received,
    state,
    /** Pousse un message à toutes les connexions ouvertes. */
    push(message: unknown) {
      sockets.forEach((socket) => socket.emit(message));
    },
    disconnect() {
      sockets[sockets.length - 1]?.close();
    },
    openLatest() {
      sockets[sockets.length - 1]?.open();
    },
  };
}

export function alert(overrides: Partial<Alert> = {}): Alert {
  return {
    id: 1,
    zone: 1,
    zone_code: "meeting-room",
    zone_name: "Salle de réunion",
    observation: null,
    rule: 7,
    rule_name: "Trop chaud",
    code: "RULE_7",
    message: "Température trop élevée",
    severity: "warning",
    trigger_value: 29,
    created_at: "2026-10-27T10:00:00Z",
    resolved_at: null,
    resolution: "",
    active: true,
    ...overrides,
  };
}

/**
 * Faux backend du tableau de bord : WebSocket (zones, mesures, alertes) et
 * API REST pour le reste (historique, règles). `extra` traite les requêtes HTTP.
 */
export function dashboardApi(extra: Handler = () => undefined, snapshot: Partial<DashboardSnapshot> = {}) {
  const realtime = mockRealtime(snapshot);
  const api = mockApi((request) => {
    const custom = extra(request);
    if (custom) return custom;
    if (request.path === "/api/alarm-admin/session/") {
      return { body: { authenticated: true, is_admin: true, username: "admin" } };
    }
    const energyHistory = request.path.match(/^\/api\/zones\/([^/]+)\/hvac-energy-history\/$/);
    if (energyHistory) return { body: { zone_code: decodeURIComponent(energyHistory[1]), estimates: [] } };
    if (request.path === "/api/alarm-rules/metadata/") return { body: metadata };
    if (request.path === "/api/climate-predictions/latest/") return { body: [] };
    if (request.path === "/api/weather/latest/") return { body: null };
    return undefined;
  });
  return { ...api, realtime };
}

/** Rend l'application complète sur `path`. */
export function renderApp(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  const view = render(
    <DashboardProvider>
      <RouterProvider router={router} />
    </DashboardProvider>,
  );
  return { ...view, router };
}
