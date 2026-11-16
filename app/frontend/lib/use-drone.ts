"use client";

import { useEffect, useState } from "react";

import { api } from "./api";
import type { DroneStatus } from "./types";

// Same as the Caretaker poll, for the same keep-alive reason (see use-latest-reading.ts).
const POLL_INTERVAL_MS = 4000;

/**
 * Polls whether the drone bridge is streaming, and its telemetry.
 * undefined until the first answer, null while the backend can't be reached.
 */
export function useDrone(): DroneStatus | null | undefined {
  const [status, setStatus] = useState<DroneStatus | null | undefined>(undefined);

  useEffect(() => {
    let cancelled = false;

    async function poll() {
      try {
        const latest = await api.getDrone();
        if (!cancelled) setStatus(latest);
      } catch {
        if (!cancelled) setStatus(null);
      }
    }

    poll();
    const timer = setInterval(poll, POLL_INTERVAL_MS);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, []);

  return status;
}
