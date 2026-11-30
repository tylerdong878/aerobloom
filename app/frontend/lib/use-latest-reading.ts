"use client";

import { useEffect, useState } from "react";

import { messageOf } from "@/app/dashboard/use-fetch";
import { monitoringLatestReading, type StoredReading } from "@/lib/client";

// The ESP32 sends a reading about every second, so polling as often shows each one. It also
// stays under uvicorn's 5 s keep-alive, which otherwise closes a connection the proxy is
// about to reuse (a 500).
const POLL_INTERVAL_MS = 1000;
// A reading older than this means the ESP32 has probably stopped sending.
const STALE_AFTER_MS = 30000;

export type LatestReading = {
  // undefined until the first response arrives; null when the ESP32 hasn't sent anything yet
  latest: StoredReading | null | undefined;
  stale: boolean;
  error: string | null;
};

/** Polls the backend for the most recent sensor reading from the garden's Caretaker. */
export function useLatestReading(gardenId: number): LatestReading {
  const [state, setState] = useState<LatestReading>({
    latest: undefined,
    stale: false,
    error: null,
  });

  useEffect(() => {
    let cancelled = false;

    async function poll() {
      let data: StoredReading | null;
      try {
        ({ data } = await monitoringLatestReading({ path: { garden_id: gardenId } }));
      } catch (error) {
        if (!cancelled) setState((current) => ({ ...current, error: messageOf(error) }));
        return;
      }
      if (cancelled) return;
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
  }, [gardenId]);

  return state;
}
