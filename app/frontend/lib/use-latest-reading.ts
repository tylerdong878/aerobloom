"use client";

import { useEffect, useState } from "react";

import { monitoringLatestReading, type StoredReading } from "@/lib/client";

// The ESP32 sends a reading every 5 seconds. Polling at 4 s stays under uvicorn's 5 s
// keep-alive, which otherwise closes a connection the proxy is about to reuse (a 500).
const POLL_INTERVAL_MS = 4000;
// A reading older than this means the ESP32 has probably stopped sending.
const STALE_AFTER_MS = 30000;

export type LatestReading = {
  // undefined until the first response arrives; null when the ESP32 hasn't sent anything yet
  latest: StoredReading | null | undefined;
  stale: boolean;
  error: string | null;
};

/** Polls the backend for the Caretaker's most recent sensor reading. */
export function useLatestReading(): LatestReading {
  const [state, setState] = useState<LatestReading>({
    latest: undefined,
    stale: false,
    error: null,
  });

  useEffect(() => {
    let cancelled = false;

    async function poll() {
      const { data, error } = await monitoringLatestReading({
        cache: "no-store",
      });
      if (cancelled) return;
      if (error || data === undefined) {
        setState((current) => ({
          ...current,
          error: "Can't reach the backend. Is it running?",
        }));
        return;
      }
      const stale =
        data !== null &&
        Date.now() - new Date(data.received_at).getTime() > STALE_AFTER_MS;
      setState({ latest: data, stale, error: null });
    }

    poll();
    const timer = setInterval(poll, POLL_INTERVAL_MS);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, []);

  return state;
}
