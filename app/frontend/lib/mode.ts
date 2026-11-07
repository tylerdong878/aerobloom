import { useSyncExternalStore } from "react";

// Live mode talks to the backend; demo mode runs the simulated garden in lib/mock.ts.
// The choice is remembered per browser. ?demo=1 or ?demo=0 in any URL sets it.

export type Mode = "live" | "demo";

const STORAGE_KEY = "aerobloom-mode";
export const DEFAULT_MODE: Mode = process.env.NEXT_PUBLIC_DEFAULT_MODE === "demo" ? "demo" : "live";

let mode: Mode = DEFAULT_MODE;
let loaded = false;
const listeners = new Set<() => void>();

function load() {
  if (loaded || typeof window === "undefined") return;
  loaded = true;
  const param = new URLSearchParams(window.location.search).get("demo");
  try {
    if (param === "1" || param === "0") {
      mode = param === "1" ? "demo" : "live";
      localStorage.setItem(STORAGE_KEY, mode);
    } else {
      const stored = localStorage.getItem(STORAGE_KEY);
      if (stored === "demo" || stored === "live") mode = stored;
    }
  } catch {
    // storage blocked: fall back to the default
  }
}

export function getMode(): Mode {
  load();
  return mode;
}

export const isDemo = () => getMode() === "demo";

export function setMode(next: Mode) {
  load();
  mode = next;
  try {
    localStorage.setItem(STORAGE_KEY, next);
  } catch {
    // storage blocked: the switch still applies until reload
  }
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function useMode() {
  return useSyncExternalStore(subscribe, getMode, () => DEFAULT_MODE);
}
