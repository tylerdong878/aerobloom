// Time remapping: stretches of the source played faster, with eased ramps.
// Everything else (events, camera, cursor) stays in source time; the
// composition maps each output frame to a source time through here.

import { TRIM_END } from "./events";

type Speedup = { from: number; to: number; speed: number };

/** Source-time ranges to fast-forward. */
export const SPEEDUPS: Speedup[] = [
  // the drone flight, until just before touchdown at ~102.8 s
  { from: 22.5, to: 102.5, speed: 10 },
  // the bed photo carousel autoplaying, after the play click
  { from: 123.5, to: 139.9, speed: 2 },
];

/** The speedup covering source time s, if any. */
export const speedupAt = (s: number) =>
  SPEEDUPS.find(({ from, to }) => s > from && s < to);

/** Source seconds spent easing into and out of each speedup. */
const RAMP = 1.5;

const smooth = (u: number) => u * u * (3 - 2 * u);

/** Playback speed at source time s. */
export const speedAt = (s: number) => {
  for (const { from, to, speed } of SPEEDUPS) {
    if (s <= from || s >= to) continue;
    const r = Math.min(RAMP, (to - from) / 2);
    const u = Math.min(1, (s - from) / r, (to - s) / r);
    return 1 + (speed - 1) * smooth(u);
  }
  return 1;
};

// table of (source time, output time), integrating dt_out = dt_src / speed
const STEP = 1 / 600;
const src: number[] = [0];
const out: number[] = [0];
for (let s = STEP; s < TRIM_END + STEP; s += STEP) {
  const mid = s - STEP / 2;
  src.push(s);
  out.push(out[out.length - 1] + STEP / speedAt(mid));
}

/** Length of the edited video in seconds. */
export const OUTPUT_DURATION = out[out.length - 1];

/** Source time shown at output time t. */
export const sourceAt = (t: number) => {
  if (t <= 0) return 0;
  let lo = 0;
  let hi = out.length - 1;
  if (t >= out[hi]) return src[hi];
  while (hi - lo > 1) {
    const m = (lo + hi) >> 1;
    if (out[m] <= t) lo = m;
    else hi = m;
  }
  const u = (t - out[lo]) / (out[hi] - out[lo]);
  return src[lo] + (src[hi] - src[lo]) * u;
};
