export type BedRange = "1h" | "24h" | "7d" | "30d" | "90d" | "180d";

/**
 * hours: how far back the range looks. average: what one soil point covers (the backend's
 * stretches for that span). tickEvery: over days, label every so many midnights.
 */
export const BED_RANGES: {
  value: BedRange;
  label: string;
  long: string;
  hours: number;
  average: string;
  tickEvery: number;
}[] = [
  { value: "1h", label: "1 h", long: "the last hour", hours: 1, average: "1-minute average", tickEvery: 1 },
  { value: "24h", label: "24 h", long: "the last 24 hours", hours: 24, average: "15-minute average", tickEvery: 1 },
  { value: "7d", label: "7 days", long: "the last 7 days", hours: 7 * 24, average: "hourly average", tickEvery: 1 },
  { value: "30d", label: "30 days", long: "the last 30 days", hours: 30 * 24, average: "hourly average", tickEvery: 5 },
  { value: "90d", label: "90 days", long: "the last 90 days", hours: 90 * 24, average: "hourly average", tickEvery: 14 },
  { value: "180d", label: "6 months", long: "the last 6 months", hours: 180 * 24, average: "hourly average", tickEvery: 30 },
];

export const isBedRange = (value: unknown): value is BedRange =>
  BED_RANGES.some((option) => option.value === value);

export const bedRange = (range: BedRange) => BED_RANGES.find((option) => option.value === range)!;

/** The bed's charts' x-axis, over [start, end], with dates in the garden's time zone. */
export type DayAxis = {
  domain: [number, number];
  ticks: number[];
  /** An x-axis label: the time of day over an hour or a day, otherwise the date. */
  tick: (t: number) => string;
  day: (t: number) => string;
  moment: (t: number) => string;
  /** What one soil point covers, for the tooltip. */
  average: string;
};

const HOUR = 3_600_000;
const FIVE_MINUTES = 5 * 60_000;

export function dayAxis(range: BedRange, end: number, timeZone: string): DayAxis {
  const { hours, tickEvery, average } = bedRange(range);
  const start = end - hours * HOUR;
  const day = new Intl.DateTimeFormat([], { month: "short", day: "numeric", timeZone });
  const clock = new Intl.DateTimeFormat([], { hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone });
  const moment = new Intl.DateTimeFormat([], {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
    timeZone,
  });
  const parts = new Intl.DateTimeFormat("en-US", { hour: "numeric", minute: "numeric", hourCycle: "h23", timeZone });
  const local = (t: number) => {
    const values = Object.fromEntries(parts.formatToParts(t).map((part) => [part.type, part.value]));
    return { hour: Number(values.hour), minute: Number(values.minute) };
  };

  let ticks: number[];
  if (hours <= 24) {
    // On the local clock, every 10 minutes over an hour and every 4 hours over a day (checked
    // every 5 minutes, so zones a half or quarter hour off UTC still land on round times)
    ticks = [];
    for (let t = Math.ceil(start / FIVE_MINUTES) * FIVE_MINUTES; t <= end; t += FIVE_MINUTES) {
      const { hour, minute } = local(t);
      if (hours === 1 ? minute % 10 === 0 : minute === 0 && hour % 4 === 0) ticks.push(t);
    }
  } else {
    // Each local midnight in the range (checked hour by hour, so daylight saving can't skip
    // one), keeping every tickEvery-th so the labels have room
    const midnights: number[] = [];
    for (let t = Math.ceil(start / HOUR) * HOUR; t <= end; t += HOUR) {
      if (local(t).hour === 0) midnights.push(t);
    }
    ticks = midnights.filter((_, index) => (midnights.length - 1 - index) % tickEvery === 0);
  }

  return {
    domain: [start, end],
    ticks,
    tick: (t) => (hours <= 24 ? clock.format(t) : day.format(t)),
    day: (t) => day.format(t),
    moment: (t) => moment.format(t),
    average,
  };
}
