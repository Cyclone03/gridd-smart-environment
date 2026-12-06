/**
 * Connexion WebSocket avec reconnexion automatique (transport bas niveau).
 * Le décodage des messages est fait par services/realtimeService.ts.
 */
import { REALTIME_PING_MS, REALTIME_RECONNECT_MS, REALTIME_SILENCE_MS } from "../constants/app";
import type { RealtimeStatus } from "../types/common";
import { buildWsUrl } from "./config";

export interface SocketHandlers {
  onMessage: (data: string) => void;
  onStatus: (status: RealtimeStatus) => void;
  /** Message JSON envoyé régulièrement pour garder la connexion ouverte. */
  keepAlive?: unknown;
  /**
   * La page redevient visible (ou le réseau revient) alors que la connexion
   * est toujours ouverte : des messages ont pu être perdus entre-temps.
   */
  onResume?: () => void;
}

export interface ReconnectingSocket {
  /** Envoie un message JSON ; retourne `false` si la connexion n'est pas ouverte. */
  send: (message: unknown) => boolean;
  /** Ferme définitivement la connexion (plus de reconnexion). */
  close: () => void;
}

/**
 * Ouvre la connexion ; elle est rétablie automatiquement après une coupure,
 * y compris une coupure silencieuse (aucun message depuis `REALTIME_SILENCE_MS`,
 * alors que le serveur répond à chaque `ping`) : sans cela, un socket mort
 * restait « connecté » et l'écran figé jusqu'au rechargement de la page.
 */
export function openReconnectingSocket(path: string, handlers: SocketHandlers): ReconnectingSocket {
  let socket: WebSocket | null = null;
  let stopped = false;
  let retryTimer: ReturnType<typeof setTimeout> | null = null;
  let pingTimer: ReturnType<typeof setInterval> | null = null;
  let lastMessageAt = Date.now();

  const send = (message: unknown) => {
    if (!socket || socket.readyState !== WebSocket.OPEN) return false;
    socket.send(JSON.stringify(message));
    return true;
  };

  const stopPing = () => {
    if (pingTimer) clearInterval(pingTimer);
    pingTimer = null;
  };

  const scheduleReconnect = () => {
    if (stopped || retryTimer) return;
    retryTimer = setTimeout(() => {
      retryTimer = null;
      connect();
    }, REALTIME_RECONNECT_MS);
  };

  /** Abandonne la connexion courante et en ouvre une nouvelle tout de suite. */
  const restart = () => {
    if (stopped) return;
    const previous = socket;
    socket = null; // ses événements (onclose tardif…) sont désormais ignorés
    stopPing();
    if (retryTimer) clearTimeout(retryTimer);
    retryTimer = null;
    previous?.close();
    handlers.onStatus("disconnected");
    connect();
  };

  const isSilent = () => Date.now() - lastMessageAt > REALTIME_SILENCE_MS;

  const heartbeat = () => {
    // Onglet masqué : les minuteries sont ralenties par le navigateur ; la
    // vérification est faite au retour (`resume`).
    if (typeof document !== "undefined" && document.visibilityState === "hidden") {
      send(handlers.keepAlive);
      return;
    }
    if (isSilent()) {
      restart();
      return;
    }
    send(handlers.keepAlive);
  };

  const resume = () => {
    if (stopped) return;
    if (typeof document !== "undefined" && document.visibilityState === "hidden") return;
    if (!socket || socket.readyState !== WebSocket.OPEN || isSilent()) {
      restart();
      return;
    }
    if (handlers.keepAlive !== undefined) send(handlers.keepAlive);
    handlers.onResume?.();
  };

  const connect = () => {
    if (stopped) return;
    handlers.onStatus("connecting");
    let current: WebSocket;
    try {
      current = new WebSocket(buildWsUrl(path));
    } catch {
      handlers.onStatus("disconnected");
      scheduleReconnect();
      return;
    }
    socket = current;
    // Les événements d'une ancienne connexion (fermée entre-temps) sont ignorés.
    const isCurrent = () => socket === current && !stopped;
    current.onopen = () => {
      if (!isCurrent()) return;
      lastMessageAt = Date.now();
      handlers.onStatus("connected");
      stopPing();
      if (handlers.keepAlive !== undefined) pingTimer = setInterval(heartbeat, REALTIME_PING_MS);
    };
    current.onmessage = (event) => {
      if (!isCurrent()) return;
      lastMessageAt = Date.now();
      handlers.onMessage(String(event.data));
    };
    current.onerror = () => {
      if (isCurrent()) handlers.onStatus("disconnected");
    };
    current.onclose = () => {
      if (!isCurrent()) return;
      stopPing();
      handlers.onStatus("disconnected");
      scheduleReconnect();
    };
  };

  const hasDocument = typeof document !== "undefined";
  const hasWindow = typeof window !== "undefined";
  if (hasDocument) document.addEventListener("visibilitychange", resume);
  if (hasWindow) window.addEventListener("online", resume);

  connect();
  return {
    send,
    close: () => {
      stopped = true;
      if (hasDocument) document.removeEventListener("visibilitychange", resume);
      if (hasWindow) window.removeEventListener("online", resume);
      stopPing();
      if (retryTimer) clearTimeout(retryTimer);
      socket?.close();
      socket = null;
    },
  };
}
