import type { BedSnapshot, HistoryEvent, Reading } from "@/lib/client";
import type { LatestReading } from "@/lib/use-latest-reading";

export type BedStatus = "healthy" | "watch" | "needs_water";

const WATCH_MARGIN = 5;

/** A bed's state from soil moisture against its threshold, or null without a reading. */
export function bedStatus(bed: BedSnapshot): BedStatus | null {
  const { moisture_pct: moisture, threshold_pct: threshold } = bed;
  if (moisture === null) return null;
  if (moisture < threshold) return "needs_water";
  if (moisture < threshold + WATCH_MARGIN) return "watch";
  return "healthy";
}

const NO_DATA = { label: "No soil data", dot: "bg-muted-foreground/40", text: "" };

export const STATUS: Record<BedStatus, { label: string; dot: string; text: string }> = {
  healthy: { label: "Healthy", dot: "bg-emerald-500", text: "text-emerald-600 dark:text-emerald-400" },
  watch: { label: "Watch", dot: "bg-amber-500", text: "text-amber-600 dark:text-amber-400" },
  needs_water: { label: "Needs water", dot: "bg-red-500", text: "text-red-600 dark:text-red-400" },
};

export const statusLook = (status: BedStatus | null) => (status ? STATUS[status] : NO_DATA);

/** Why a bed has its status, such as "soil 33%, close to 30%", or null without a reading. */
export function statusReason(bed: BedSnapshot): string | null {
  const status = bedStatus(bed);
  if (status === null || bed.moisture_pct === null) return null;
  const soil = `soil ${Math.round(bed.moisture_pct)}%`;
  if (status === "needs_water") return `${soil}, below ${bed.threshold_pct}%`;
  if (status === "watch") return `${soil}, close to ${bed.threshold_pct}%`;
  return soil;
}

export function eventDot(event: HistoryEvent) {
  if (event.type === "alert") return STATUS.needs_water.dot;
  if (event.type === "water") return "bg-sky-500";
  return "bg-muted-foreground/60";
}

export function sensorStatus({ latest, stale, error }: LatestReading) {
  if (error) return { label: "Backend offline", dot: "bg-destructive" };
  if (latest === undefined) return { label: "Connecting…", dot: "bg-muted-foreground/40" };
  if (latest === null) return { label: "Waiting for the ESP32", dot: "bg-muted-foreground/40" };
  if (stale) return { label: `Stale, last at ${clock(latest.received_at)}`, dot: "bg-amber-500" };
  return { label: `Live from ${latest.reading.device_id}`, dot: "bg-emerald-500" };
}

/** A reading whose BME280 values are all there. */
export type AirReading = Reading & {
  air_temperature_c: number;
  air_humidity_percent: number;
  air_pressure_hpa: number;
};

/** False when the Caretaker has no BME280, or its values are outside what the sensor can
 * measure, usually a failed read. */
export function airReadingValid(reading: Reading): reading is AirReading {
  return (
    reading.air_temperature_c != null &&
    reading.air_humidity_percent != null &&
    reading.air_pressure_hpa != null &&
    reading.air_temperature_c >= -40 &&
    reading.air_temperature_c <= 85 &&
    reading.air_pressure_hpa >= 300 &&
    reading.air_pressure_hpa <= 1100
  );
}

/** The sensors measure in °C; the app shows °F. */
export const fahrenheit = (celsius: number) => (celsius * 9) / 5 + 32;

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
