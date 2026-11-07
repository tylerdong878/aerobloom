"use client";

import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";

import { errorKind, type ErrorKind } from "./errors";

// A shared one-second clock, so "4 s ago" labels and heartbeat checks stay in step.
let clock = 0;
let clockTimer: ReturnType<typeof setInterval> | undefined;
const clockListeners = new Set<() => void>();

function subscribeClock(listener: () => void) {
  clockListeners.add(listener);
  if (!clockTimer) {
    clock = Date.now();
    clockTimer = setInterval(() => {
      clock = Date.now();
      clockListeners.forEach((l) => l());
    }, 1000);
  }
  return () => {
    clockListeners.delete(listener);
    if (!clockListeners.size) {
      clearInterval(clockTimer);
      clockTimer = undefined;
    }
  };
}

/** Current time in ms, ticking each second. 0 during server rendering. */
export function useNow() {
  return useSyncExternalStore(subscribeClock, () => clock, () => 0);
}

interface ResourceState<T> {
  key: string;
  data?: T;
  error?: string;
  errorKind?: ErrorKind;
}

/**
 * Loads data for `key` and reloads when it changes. A change to `refresh`, or a call to
 * `reload()`, fetches again while still showing the last data, so live updates don't
 * flash a skeleton.
 */
export function useResource<T>(key: string, load: () => Promise<T>, refresh?: string | number | null) {
  const loadRef = useRef(load);
  useEffect(() => {
    loadRef.current = load;
  });
  const [nonce, setNonce] = useState(0);
  const [state, setState] = useState<ResourceState<T>>({ key: "" });

  useEffect(() => {
    let cancelled = false;
    loadRef.current().then(
      (data) => {
        if (!cancelled) setState({ key, data });
      },
      (error: unknown) => {
        if (cancelled) return;
        const message = error instanceof Error ? error.message : String(error);
        setState((prev) => ({
          key,
          data: prev.key === key ? prev.data : undefined,
          error: message,
          errorKind: errorKind(error),
        }));
      },
    );
    return () => {
      cancelled = true;
    };
  }, [key, nonce, refresh]);

  const reload = useCallback(() => setNonce((n) => n + 1), []);
  const current = state.key === key;
  return {
    data: current ? state.data : undefined,
    error: current ? state.error : undefined,
    errorKind: current ? state.errorKind : undefined,
    loading: !current,
    reload,
  };
}

/** Runs an async action once at a time and remembers its error. */
export function useAction<A extends unknown[]>(action: (...args: A) => Promise<unknown>) {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = useCallback(
    async (...args: A) => {
      setPending(true);
      setError(null);
      try {
        await action(...args);
        return true;
      } catch (e) {
        setError(e instanceof Error ? e.message : String(e));
        return false;
      } finally {
        setPending(false);
      }
    },
    [action],
  );
  return { run, pending, error, clearError: useCallback(() => setError(null), []) };
}
