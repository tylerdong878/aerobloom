export type BedRange = "7d" | "30d" | "90d";

export const BED_RANGES: { value: BedRange; label: string; days: number; tickEvery: number }[] = [
  { value: "7d", label: "7 days", days: 7, tickEvery: 1 },
  { value: "30d", label: "30 days", days: 30, tickEvery: 5 },
  { value: "90d", label: "90 days", days: 90, tickEvery: 14 },
];

export const isBedRange = (value: unknown): value is BedRange =>
  BED_RANGES.some((option) => option.value === value);

/** The bed's charts' x-axis, over [start, end], with dates in the garden's time zone. */
export type DayAxis = {
  domain: [number, number];
  ticks: number[];
  day: (t: number) => string;
  moment: (t: number) => string;
};

export function dayAxis(range: BedRange, end: number, timeZone: string): DayAxis {
  const { days, tickEvery } = BED_RANGES.find((option) => option.value === range)!;
  const start = end - days * 86_400_000;
  const day = new Intl.DateTimeFormat([], { month: "short", day: "numeric", timeZone });
  const moment = new Intl.DateTimeFormat([], {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
    timeZone,
  });
  const hourOf = new Intl.DateTimeFormat("en-US", { hour: "numeric", hourCycle: "h23", timeZone });

  // Each local midnight in the range (checked hour by hour, so daylight saving can't skip one),
  // keeping every tickEvery-th so the labels have room
  const midnights: number[] = [];
  for (let t = Math.ceil(start / 3_600_000) * 3_600_000; t <= end; t += 3_600_000) {
    if (Number(hourOf.format(t)) === 0) midnights.push(t);
  }
  const ticks = midnights.filter((_, index) => (midnights.length - 1 - index) % tickEvery === 0);

  return { domain: [start, end], ticks, day: (t) => day.format(t), moment: (t) => moment.format(t) };
}
