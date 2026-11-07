import type { BedStatus, EventType } from "./types";

export const STRESS_ALERT = 0.7;
export const STRESS_WATCH = 0.4;
const WATCH_MARGIN = 5;

/** The single rule for a bed's state, used by the map, pills and lists alike. */
export function bedStatus(bed: {
  moisture_pct: number | null;
  stress: number | null;
  threshold_pct: number;
}): BedStatus | null {
  const { moisture_pct: moisture, stress, threshold_pct: threshold } = bed;
  if (moisture === null && stress === null) return null;
  if ((moisture !== null && moisture < threshold) || (stress ?? 0) >= STRESS_ALERT) {
    return "needs_water";
  }
  if (
    (moisture !== null && moisture < threshold + WATCH_MARGIN) ||
    (stress ?? 0) >= STRESS_WATCH
  ) {
    return "watch";
  }
  return "healthy";
}

export const STATUS_LOOK: Record<
  BedStatus,
  { label: string; dot: string; pill: string; text: string; bar: string; color: string }
> = {
  healthy: {
    label: "Healthy",
    dot: "bg-ok",
    pill: "bg-ok-soft text-ok-text",
    text: "text-ok-text",
    bar: "bg-ok",
    color: "var(--color-ok)",
  },
  watch: {
    label: "Watch",
    dot: "bg-watch",
    pill: "bg-watch-soft text-watch-text",
    text: "text-watch-text",
    bar: "bg-watch",
    color: "var(--color-watch)",
  },
  needs_water: {
    label: "Needs water",
    dot: "bg-alert",
    pill: "bg-alert-soft text-alert-text",
    text: "text-alert-text",
    bar: "bg-alert",
    color: "var(--color-alert)",
  },
};

export const EVENT_LOOK: Record<EventType, { label: string; pill: string; dot: string }> = {
  inspect: { label: "Inspection", pill: "bg-ok-soft text-ok-text", dot: "bg-ok" },
  water: { label: "Watering", pill: "bg-water-soft text-water-text", dot: "bg-water-text" },
  alert: { label: "Alert", pill: "bg-alert-soft text-alert-text", dot: "bg-alert" },
  flight: { label: "Flight", pill: "bg-sand text-sand-text", dot: "bg-sand-text" },
};

/** Activity dots follow what the event means for the garden, not just its type. */
export function eventDot(event: { type: EventType; result: string }) {
  if (event.type === "alert") return event.result === "Watching" ? "bg-watch" : "bg-alert";
  if (event.type === "inspect" && event.result === "Flagged") return "bg-alert";
  if (event.type === "inspect" && event.result === "Watching") return "bg-watch";
  return EVENT_LOOK[event.type].dot;
}

export function lightLabel(lux: number | null) {
  if (lux === null) return "No data";
  if (lux < 10) return "Dark";
  if (lux < 150) return "Low";
  if (lux < 400) return "Partial";
  return "Good";
}
