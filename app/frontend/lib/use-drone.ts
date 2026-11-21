"use client";

import { useEffect, useState } from "react";

import { messageOf } from "@/app/dashboard/use-fetch";

import { type DroneStatus, droneCancelInspection, droneInspectBed, droneStatus } from "./client";

// Same as the Caretaker poll, for the same keep-alive reason (see use-latest-reading.ts).
const POLL_INTERVAL_MS = 4000;
// While the drone flies, so the progress moves along
const FLYING_POLL_MS = 1000;

/**
 * Polls whether the garden's drone is streaming, its telemetry and its inspection flight.
 * Another garden's drone counts as not connected. undefined until the first answer, null
 * while the backend can't be reached.
 */
export function useDrone(gardenId: number): DroneStatus | null | undefined {
  const [status, setStatus] = useState<DroneStatus | null | undefined>(undefined);
  const flying = (status?.mission?.active ?? false) || Boolean(status?.tour);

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
    const timer = setInterval(poll, flying ? FLYING_POLL_MS : POLL_INTERVAL_MS);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [gardenId, flying]);

  return status;
}

/** Sending the drone to inspect a bed, and stopping it, with why it couldn't. */
export function useFlightControls(gardenId: number) {
  const [error, setError] = useState<string | null>(null);

  async function fly(bedId: number) {
    setError(null);
    try {
      await droneInspectBed({ body: { bed_id: bedId } });
    } catch (flightError) {
      setError(messageOf(flightError));
    }
  }

  async function stop() {
    setError(null);
    try {
      await droneCancelInspection({ query: { garden_id: gardenId } });
    } catch (stopError) {
      setError(messageOf(stopError));
    }
  }

  return { fly, stop, error };
}
