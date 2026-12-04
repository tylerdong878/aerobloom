import { fahrenheit } from "@/app/dashboard/status";
import type { ReadingBucket, ReadingHistory } from "@/lib/client";

export type HistoryRange = ReadingHistory["range"];

export const RANGES: { value: HistoryRange; label: string; long: string }[] = [
  { value: "1h", label: "1 h", long: "the last hour" },
  { value: "24h", label: "24 h", long: "the last 24 hours" },
  { value: "7d", label: "7 days", long: "the last 7 days" },
  { value: "30d", label: "30 days", long: "the last 30 days" },
];

/** One point on the charts: a stretch of readings, with its time as a number for the x-axis. */
export type Row = ReadingBucket & {
  t: number;
  // The temperatures in °F, as the page shows them; the backend's are in °C
  temperature_f: number | null;
  temperature_min_f: number | null;
  temperature_max_f: number | null;
  // [min, max] for the shaded band behind the line, or null to leave a gap
  temperatureBand: [number, number] | null;
  humidityBand: [number, number] | null;
};

export function toRows(history: ReadingHistory): Row[] {
  return history.buckets.map((bucket) => {
    const min = toF(bucket.temperature_min_c);
    const max = toF(bucket.temperature_max_c);
    return {
      ...bucket,
      t: Date.parse(bucket.ts),
      temperature_f: toF(bucket.temperature_c),
      temperature_min_f: min,
      temperature_max_f: max,
      temperatureBand: band(min, max),
      humidityBand: band(bucket.humidity_min_percent, bucket.humidity_max_percent),
    };
  });
}

const toF = (celsius: number | null) => (celsius === null ? null : fahrenheit(celsius));

const band = (min: number | null, max: number | null): [number, number] | null =>
  min === null || max === null ? null : [min, max];

const FIVE_MINUTES = 5 * 60_000;
const QUARTER_HOUR = 15 * 60_000;

/** How the charts write times, in the garden's time zone (the stretches start on its midnight). */
export type TimeFormat = {
  /** An x-axis label. */
  tick: (t: number) => string;
  /** The stretch a point covers, for tooltips and the table: "Nov 20, 14:05–14:10". */
  stretch: (t: number) => string;
  /** The x-axis positions: round hours or days, so labels land on times people read. Found
   *  on the calendar, not among the stretches, so they show however the stretches line up. */
  ticks: (rows: Row[]) => number[];
};

export function timeFormat(range: HistoryRange, bucketSeconds: number, timeZone: string): TimeFormat {
  const clock = new Intl.DateTimeFormat([], { hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone });
  const day = new Intl.DateTimeFormat([], { month: "short", day: "numeric", timeZone });
  const weekday = new Intl.DateTimeFormat([], { weekday: "short", day: "numeric", timeZone });
  const parts = new Intl.DateTimeFormat("en-US", {
    hour: "numeric",
    minute: "numeric",
    day: "numeric",
    hourCycle: "h23",
    timeZone,
  });

  const local = (t: number) => {
    const values = Object.fromEntries(parts.formatToParts(t).map((part) => [part.type, part.value]));
    return { hour: Number(values.hour), minute: Number(values.minute), day: Number(values.day) };
  };
  // Every 10 minutes over an hour, every 4 hours over a day, each midnight over a week,
  // every fifth day over a month
  const isTick = (t: number) => {
    const { hour, minute, day: date } = local(t);
    if (range === "1h") return minute % 10 === 0;
    if (minute !== 0) return false;
    if (range === "24h") return hour % 4 === 0;
    if (range === "7d") return hour === 0;
    return hour === 0 && date % 5 === 1;
  };

  // Worked out once per set of rows: the charts and the heatmap all ask, on every hover
  let cache: { rows: Row[]; ticks: number[] } | null = null;

  return {
    tick: (t) =>
      range === "1h" || range === "24h" ? clock.format(t) : range === "7d" ? weekday.format(t) : day.format(t),
    stretch: (t) => `${day.format(t)}, ${clock.format(t)}–${clock.format(t + bucketSeconds * 1000)}`,
    ticks: (rows) => {
      if (cache?.rows === rows) return cache.ticks;
      const first = rows[0]?.t;
      const last = rows.at(-1)?.t;
      if (first === undefined || last === undefined) return [];
      // Every quarter hour, so zones a half or quarter hour off UTC get their round hours too
      // (every 5 minutes over an hour, for its 10-minute ticks)
      const step = range === "1h" ? FIVE_MINUTES : QUARTER_HOUR;
      const found: number[] = [];
      for (let t = Math.ceil(first / step) * step; t <= last; t += step) {
        if (isTick(t)) found.push(t);
      }
      cache = { rows, ticks: found };
      return found;
    },
  };
}

/** The lowest and highest of a value over the rows, ignoring stretches without it. */
export function extent(rows: Row[], low: (row: Row) => number | null, high = low) {
  const lows = rows.map(low).filter((value): value is number => value !== null);
  const highs = rows.map(high).filter((value): value is number => value !== null);
  return lows.length ? { min: Math.min(...lows), max: Math.max(...highs) } : null;
}
