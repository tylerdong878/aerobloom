"use client";

import { useCallback, useEffect, useState } from "react";

import { api } from "./api";
import type { SimView } from "./types";

// The simulator reports every second; its clock can run a day a minute.
const POLL_INTERVAL_MS = 2000;
// Outside sim mode, just enough to notice the backend restarting in it.
const IDLE_POLL_INTERVAL_MS = 30000;

/**
 * Polls the simulated garden (GET /api/sim). undefined until the first answer, null while
 * the backend can't be reached. `set` applies new controls and shows them at once.
 */
export function useSim() {
  const [sim, setSim] = useState<SimView | null | undefined>(undefined);
  const enabled = sim?.enabled ?? false;

  useEffect(() => {
    let cancelled = false;

    async function poll() {
      try {
        const latest = await api.getSim();
        if (!cancelled) setSim(latest);
      } catch {
        if (!cancelled) setSim(null);
      }
    }

    poll();
    const timer = setInterval(poll, enabled ? POLL_INTERVAL_MS : IDLE_POLL_INTERVAL_MS);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [enabled]);

  const set = useCallback(async (patch: Parameters<typeof api.updateSim>[0]) => {
    setSim(await api.updateSim(patch));
  }, []);

  return { sim, set };
}
