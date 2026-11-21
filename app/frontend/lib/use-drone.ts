"use client";

import { useEffect, useState } from "react";

import { type DroneStatus, droneStatus } from "./client";

// Same as the Caretaker poll, for the same keep-alive reason (see use-latest-reading.ts).
const POLL_INTERVAL_MS = 4000;

/**
 * Polls whether the garden's drone is streaming, and its telemetry. Another garden's drone
 * counts as not connected. undefined until the first answer, null while the backend can't be reached.
 */
export function useDrone(gardenId: number): DroneStatus | null | undefined {
  const [status, setStatus] = useState<DroneStatus | null | undefined>(undefined);

  useEffect(() => {
    let cancelled = false;

    async function poll() {
      try {
        const { data } = await droneStatus({ query: { garden_id: gardenId } });
        if (!cancelled) setStatus(data);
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
  }, [gardenId]);

  return status;
}
