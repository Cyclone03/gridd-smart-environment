import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { REALTIME_PING_MS, REALTIME_SILENCE_MS } from "../src/constants/app";
import { openReconnectingSocket } from "../src/requests/realtimeSocket";

class SilentSocket {
  static readonly CONNECTING = 0;
  static readonly OPEN = 1;
  static readonly CLOSING = 2;
  static readonly CLOSED = 3;
  static all: SilentSocket[] = [];
  readyState = SilentSocket.CONNECTING;
  sent: string[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((event: { data: string }) => void) | null = null;
  onclose: (() => void) | null = null;
  onerror: (() => void) | null = null;

  constructor(readonly url: string) {
    SilentSocket.all.push(this);
  }

  open() {
    this.readyState = SilentSocket.OPEN;
    this.onopen?.();
  }

  /** Une connexion à moitié ouverte : `close()` ne déclenche jamais `onclose`. */
  close() {
    this.readyState = SilentSocket.CLOSING;
  }

  send(raw: string) {
    this.sent.push(raw);
  }

  receive(message: unknown) {
    this.onmessage?.({ data: JSON.stringify(message) });
  }
}

const latest = () => SilentSocket.all[SilentSocket.all.length - 1];

describe("connexion temps réel", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    SilentSocket.all = [];
    vi.stubGlobal("WebSocket", SilentSocket);
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("rouvre une connexion devenue muette (aucun pong)", () => {
    const statuses: string[] = [];
    const socket = openReconnectingSocket("/ws/dashboard/", {
      keepAlive: { action: "ping" },
      onMessage: () => {},
      onStatus: (status) => statuses.push(status),
    });
    latest().open();
    vi.advanceTimersByTime(REALTIME_SILENCE_MS + REALTIME_PING_MS);

    expect(SilentSocket.all).toHaveLength(2);
    expect(statuses).toContain("disconnected");
    socket.close();
  });

  it("garde une connexion qui répond aux pings", () => {
    const socket = openReconnectingSocket("/ws/dashboard/", {
      keepAlive: { action: "ping" },
      onMessage: () => {},
      onStatus: () => {},
    });
    latest().open();
    for (let elapsed = 0; elapsed < REALTIME_SILENCE_MS * 3; elapsed += REALTIME_PING_MS) {
      vi.advanceTimersByTime(REALTIME_PING_MS);
      latest().receive({ event: "pong" });
    }

    expect(SilentSocket.all).toHaveLength(1);
    socket.close();
  });

  it("au retour sur l'onglet, redemande l'état si la connexion est ouverte", () => {
    const onResume = vi.fn();
    const socket = openReconnectingSocket("/ws/dashboard/", {
      keepAlive: { action: "ping" },
      onResume,
      onMessage: () => {},
      onStatus: () => {},
    });
    latest().open();
    document.dispatchEvent(new Event("visibilitychange"));

    expect(onResume).toHaveBeenCalledTimes(1);
    expect(SilentSocket.all).toHaveLength(1);
    socket.close();
  });

  it("au retour du réseau, rouvre tout de suite une connexion fermée", () => {
    const socket = openReconnectingSocket("/ws/dashboard/", {
      onMessage: () => {},
      onStatus: () => {},
    });
    latest().open();
    latest().readyState = SilentSocket.CLOSED;
    window.dispatchEvent(new Event("online"));

    expect(SilentSocket.all).toHaveLength(2);
    socket.close();
    window.dispatchEvent(new Event("online"));
    expect(SilentSocket.all).toHaveLength(2);
  });
});
