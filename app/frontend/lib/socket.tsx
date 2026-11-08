"use client";

import { createContext, useContext, useEffect, useReducer, type ReactNode } from "react";

import { api, WS_URL } from "./api";
import { subscribeMock } from "./mock";
import { useMode } from "./mode";
import type { Detection, HistoryEvent, LiveMessage, LogLine, Mission, NodeStatus, Telemetry } from "./types";

const LOG_LIMIT = 200;
const DRONE_TIMEOUT_MS = 3000;
const NODE_TIMEOUT_MS = 30_000;

export interface LiveState {
  connection: "connecting" | "live" | "offline";
  telemetry: Telemetry | null;
  telemetryAt: number | null;
  mission: Mission | null;
  detection: Detection | null;
  node: NodeStatus | null;
  log: LogLine[];
  /** Events pushed since the page loaded, newest first. */
  events: HistoryEvent[];
  demo: boolean;
  /** False until the first connection attempt has an outcome. */
  settled: boolean;
}

type Action =
  | { kind: "message"; message: LiveMessage; at: number }
  | { kind: "connection"; value: LiveState["connection"] };

const initial: LiveState = {
  connection: "connecting",
  telemetry: null,
  telemetryAt: null,
  mission: null,
  detection: null,
  node: null,
  log: [],
  events: [],
  demo: false,
  settled: false,
};

function reduce(state: LiveState, action: Action): LiveState {
  if (action.kind === "connection") {
    return { ...state, connection: action.value, settled: state.settled || action.value !== "connecting" };
  }
  const { message, at } = action;
  const live = state.connection === "live" && state.settled ? state : { ...state, connection: "live" as const, settled: true };
  switch (message.type) {
    case "telemetry":
      return { ...live, telemetry: message.data, telemetryAt: at };
    case "mission":
      return { ...live, mission: message.data };
    case "detection":
      return { ...live, detection: message.data };
    case "node":
      return { ...live, node: message.data };
    case "log":
      return { ...live, log: [message.data, ...state.log].slice(0, LOG_LIMIT) };
    case "event":
      return { ...live, events: [message.data, ...state.events].slice(0, 50) };
  }
}

const LiveContext = createContext<LiveState>(initial);

/** Remounts everything below it when the mode changes, so no live data leaks into demo or back. */
export function LiveProvider({ children }: { children: ReactNode }) {
  const mode = useMode();
  return (
    <LiveSession key={mode} demo={mode === "demo"}>
      {children}
    </LiveSession>
  );
}

function LiveSession({ demo, children }: { demo: boolean; children: ReactNode }) {
  const [state, dispatch] = useReducer(reduce, demo, (d) => ({ ...initial, demo: d }));

  useEffect(() => {
    const receive = (message: LiveMessage) => dispatch({ kind: "message", message, at: Date.now() });
    if (demo) return subscribeMock(receive);

    let socket: WebSocket | null = null;
    let retryTimer: ReturnType<typeof setTimeout> | undefined;
    let attempt = 0;
    let closed = false;

    const connect = () => {
      socket = new WebSocket(WS_URL);
      socket.onopen = () => {
        attempt = 0;
        dispatch({ kind: "connection", value: "live" });
      };
      socket.onmessage = (event) => {
        try {
          receive(JSON.parse(event.data) as LiveMessage);
        } catch {
          // ignore malformed frames
        }
      };
      socket.onclose = () => {
        if (closed) return;
        dispatch({ kind: "connection", value: "offline" });
        retryTimer = setTimeout(() => {
          dispatch({ kind: "connection", value: "connecting" });
          connect();
        }, Math.min(15_000, 1000 * 2 ** attempt++));
      };
    };
    connect();

    // The Caretaker already reports over REST; poll it until /ws carries node messages.
    const pollNode = () =>
      api.getNode().then((node) => node && receive({ type: "node", data: node }), () => {});
    pollNode();
    // Under uvicorn's 5 s keep-alive: polling on exactly 5 s raced its idle timeout, so the
    // Next proxy sometimes reused a connection uvicorn was closing (ECONNRESET, a 500).
    const nodeTimer = setInterval(pollNode, 4000);

    return () => {
      closed = true;
      clearTimeout(retryTimer);
      clearInterval(nodeTimer);
      socket?.close();
    };
  }, [demo]);

  return <LiveContext.Provider value={state}>{children}</LiveContext.Provider>;
}

export const useLive = () => useContext(LiveContext);

/** Id of the newest live event that matches, for refreshing data when something happens. */
export function useEventKey(match?: (event: HistoryEvent) => boolean) {
  const { events } = useLive();
  return (match ? events.find(match) : events[0])?.id ?? 0;
}

export const isMissionActive = (mission: Mission | null): mission is Mission =>
  !!mission && mission.status !== "complete" && mission.status !== "aborted";

export type Tone = "ok" | "watch" | "alert" | "water" | "offline";

export function droneLink(live: LiveState, now: number): { tone: Tone; label: string; online: boolean } {
  const fresh = live.telemetryAt !== null && (now === 0 || now - live.telemetryAt < DRONE_TIMEOUT_MS);
  if (!live.telemetry || !fresh) return { tone: "offline", label: "Drone offline", online: false };
  const m = live.mission;
  if (isMissionActive(m)) {
    const label = {
      flying: "In flight",
      paused: "Paused, hovering",
      returning: "Returning home",
      landing: "Landing",
    }[m.status as "flying" | "paused" | "returning" | "landing"];
    return { tone: m.status === "flying" ? "ok" : "watch", label, online: true };
  }
  return live.telemetry.flying
    ? { tone: "ok", label: "In flight", online: true }
    : { tone: "ok", label: "Drone ready", online: true };
}

export function nodeLink(live: LiveState, now: number): { tone: Tone; label: string; online: boolean } {
  const beat = live.node?.heartbeat_at ? Date.parse(live.node.heartbeat_at) : null;
  const fresh = beat !== null && (now === 0 || now - beat < NODE_TIMEOUT_MS);
  if (!live.node || !fresh) return { tone: "offline", label: "Irrigation offline", online: false };
  if (live.node.pump === "running") {
    return { tone: "water", label: `Watering Bed ${live.node.pump_bed_id ?? ""}`.trim(), online: true };
  }
  return { tone: "ok", label: "Irrigation node online", online: true };
}
