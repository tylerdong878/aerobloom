// All times are local, 24-hour, and formatted the same way on every screen.
const LOCALE = "en-US";

const timeFmt = new Intl.DateTimeFormat(LOCALE, { hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
const timeSecFmt = new Intl.DateTimeFormat(LOCALE, {
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hourCycle: "h23",
});
const dateFmt = new Intl.DateTimeFormat(LOCALE, { month: "short", day: "numeric" });
const weekdayFmt = new Intl.DateTimeFormat(LOCALE, { weekday: "short" });

const toDate = (value: string | number | Date) => (value instanceof Date ? value : new Date(value));

export const fmtTime = (value: string | number | Date) => timeFmt.format(toDate(value));
export const fmtTimeSec = (value: string | number | Date) => timeSecFmt.format(toDate(value));
export const fmtDate = (value: string | number | Date) => dateFmt.format(toDate(value));
export const fmtWeekday = (value: string | number | Date) => weekdayFmt.format(toDate(value));

/** "Nov 7 18:11" */
export const fmtDayTime = (value: string | number | Date) =>
  `${fmtDate(value)} ${fmtTime(value)}`;

export function isSameDay(a: string | number | Date, b: string | number | Date) {
  return toDate(a).toDateString() === toDate(b).toDateString();
}

/** "4 s ago", "12 min ago", "at 18:04", "Nov 5, 07:04" */
export function fmtWhen(value: string, now: number) {
  const diff = Math.max(0, now - toDate(value).getTime());
  if (diff < 60_000) return `${Math.round(diff / 1000)} s ago`;
  if (diff < 3_600_000) return `${Math.round(diff / 60_000)} min ago`;
  if (isSameDay(value, now)) return `at ${fmtTime(value)}`;
  return `${fmtDate(value)}, ${fmtTime(value)}`;
}

/** "Today 18:05", "Nov 5, 07:04" */
export function fmtShortStamp(value: string, now: number) {
  return isSameDay(value, now) ? `Today ${fmtTime(value)}` : `${fmtDate(value)}, ${fmtTime(value)}`;
}

export function fmtAgo(value: string, now: number) {
  const s = Math.max(0, Math.round((now - toDate(value).getTime()) / 1000));
  if (s < 90) return `${s} s ago`;
  if (s < 5400) return `${Math.round(s / 60)} min ago`;
  return `${Math.round(s / 3600)} h ago`;
}

/** "Today", "Tomorrow", or a weekday */
export function fmtDayWord(value: string | number | Date, now: number) {
  if (isSameDay(value, now)) return "Today";
  if (isSameDay(value, now + 86_400_000)) return "Tomorrow";
  return fmtWeekday(value);
}

/** "03:42" */
export function fmtClock(totalSeconds: number) {
  const s = Math.max(0, Math.floor(totalSeconds));
  return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
}

export const fmtStress = (stress: number | null) => (stress === null ? "—" : stress.toFixed(2));
export const fmtPct = (value: number | null) => (value === null ? "—" : `${Math.round(value)}%`);
export const fmtLiters = (liters: number) => `${liters.toFixed(liters < 1 ? 2 : 1)} L`;

/** Local calendar date as YYYY-MM-DD. */
export function isoDay(value: string | number | Date) {
  const d = toDate(value);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}
