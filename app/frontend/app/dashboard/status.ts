import type { Reading } from "@/lib/client";
import type { LatestReading } from "@/lib/use-latest-reading";
import type { BedSnapshot, BedStatus, HistoryEvent } from "@/lib/types";

// The same thresholds the backend uses for its inspection verdicts (routers/inspections.py).
export const STRESS_ALERT = 0.7;
export const STRESS_WATCH = 0.4;
const WATCH_MARGIN = 5;

/** A bed's state from soil moisture and its latest inspection, or null with neither. */
export function bedStatus(bed: BedSnapshot): BedStatus | null {
  const { moisture_pct: moisture, stress, threshold_pct: threshold } = bed;
  if (moisture === null && stress === null) return null;
  if ((moisture !== null && moisture < threshold) || (stress ?? 0) >= STRESS_ALERT) {
    return "needs_water";
  }
  if ((moisture !== null && moisture < threshold + WATCH_MARGIN) || (stress ?? 0) >= STRESS_WATCH) {
    return "watch";
  }
  return "healthy";
}

const NO_DATA = { label: "Not inspected", dot: "bg-muted-foreground/40", text: "" };

export const STATUS: Record<BedStatus, { label: string; dot: string; text: string }> = {
  healthy: { label: "Healthy", dot: "bg-emerald-500", text: "text-emerald-600 dark:text-emerald-400" },
  watch: { label: "Watch", dot: "bg-amber-500", text: "text-amber-600 dark:text-amber-400" },
  needs_water: { label: "Needs attention", dot: "bg-red-500", text: "text-red-600 dark:text-red-400" },
};

export const statusLook = (status: BedStatus | null) => (status ? STATUS[status] : NO_DATA);

/** Activity dots follow what the event means for the garden, not just its type. */
export function eventDot(event: HistoryEvent) {
  if (event.result === "Flagged") return STATUS.needs_water.dot;
  if (event.result === "Watching") return STATUS.watch.dot;
  if (event.type === "alert") return STATUS.needs_water.dot;
  if (event.type === "water") return "bg-sky-500";
  return STATUS.healthy.dot;
}

export function sensorStatus({ latest, stale, error }: LatestReading) {
  if (error) return { label: "Backend offline", dot: "bg-destructive" };
  if (latest === undefined) return { label: "Connecting…", dot: "bg-muted-foreground/40" };
  if (latest === null) return { label: "Waiting for the ESP32", dot: "bg-muted-foreground/40" };
  if (stale) return { label: `Stale, last at ${clock(latest.received_at)}`, dot: "bg-amber-500" };
  return { label: `Live from ${latest.reading.device_id}`, dot: "bg-emerald-500" };
}

/** False when the BME280 values are outside what the sensor can measure, usually a failed read. */
export function airReadingValid(reading: Reading) {
  return (
    reading.air_temperature_c >= -40 &&
    reading.air_temperature_c <= 85 &&
    reading.air_pressure_hpa >= 300 &&
    reading.air_pressure_hpa <= 1100
  );
}

export function clock(iso: string) {
  return new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false });
}

/** "12 min ago", "3 h ago", "2 days ago". */
export function ago(iso: string, now: number) {
  const minutes = Math.max(0, Math.round((now - new Date(iso).getTime()) / 60_000));
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 48) return `${hours} h ago`;
  return `${Math.round(hours / 24)} days ago`;
}
