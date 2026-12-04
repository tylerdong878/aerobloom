// Pure functions of time for the camera (zoom + pan) and the cursor.
// Remotion renders frames out of order, so everything here is computed
// from the event list and the current time, with no frame-to-frame state.

import { Easing, interpolate, spring } from "remotion";
import { SOURCE_H, SOURCE_W, type DemoEvent } from "./events";

// ---- tuning -------------------------------------------------------------

/** Gap with nothing happening after which the camera zooms back out (s). */
const IDLE_GAP = 3;
/** Camera starts moving this long before an event (s). */
const CAMERA_LEAD = 0.75;
const leadOf = (e: DemoEvent) => e.lead ?? CAMERA_LEAD;
/** Camera holds on the last event of a run this long before zooming out (s). */
const CAMERA_HOLD = 1.6;
/** Zoom bounds for a run of events. */
const ZOOM_MAX = 1.8;
const ZOOM_MIN = 1.3;
/** Jumps longer than this (source px) start a new zoom run when time allows. */
const FAR = 1100;
/** Margin (source px) kept around a run's events when picking its zoom. */
const FIT_MARGIN = 300;

/** Cursor arrives this long before the click lands (s). */
const CURSOR_LEAD = 0.22;
/** Cursor hides after this long without moving (s). */
const CURSOR_IDLE_HIDE = 4.5;

const CAMERA_SPRING = { mass: 1, stiffness: 90, damping: 19 }; // ~critically damped
const PAN_SPRING = { mass: 1, stiffness: 110, damping: 21 };

// ---- helpers --------------------------------------------------------------

const endOf = (e: DemoEvent) => ("t2" in e && e.t2 !== undefined ? e.t2 : e.t);

const zooms = (e: DemoEvent) =>
  e.type !== "hover" && e.type !== "move" && !e.noZoom;

type Key = { t: number; v: number };

/** Sum of springs: starts at keys[0].v, each key springs towards its value. */
const springTrack = (
  keys: Key[],
  frame: number,
  fps: number,
  config: typeof CAMERA_SPRING,
) => {
  let v = keys[0].v;
  for (let i = 1; i < keys.length; i++) {
    const f = frame - keys[i].t * fps;
    if (f <= 0) break;
    v += (keys[i].v - keys[i - 1].v) * spring({ frame: f, fps, config });
  }
  return v;
};

// ---- camera -------------------------------------------------------------

/**
 * zoom, plus the pan as a fraction of the travel allowed at that zoom:
 * nx = -1 puts the window's left edge at its resting position, +1 its right
 * edge, 0 is centred. Springing (nx, ny) instead of a clamped focus point
 * keeps pans straight: both axes move together and never hit a limit
 * mid-move.
 */
export type Camera = { zoom: number; nx: number; ny: number };

type CameraTracks = { zoom: Key[]; nx: Key[]; ny: Key[] };

/** Pan target that puts source point (x, y) as near centre as zoom z allows. */
const panTo = (x: number, y: number, z: number) => {
  const travel = 1 - 1 / z;
  if (travel < 1e-3) return { nx: 0, ny: 0 };
  const c = (v: number) => Math.max(-1, Math.min(1, v));
  return {
    nx: c((x - SOURCE_W / 2) / ((SOURCE_W / 2) * travel)),
    ny: c((y - SOURCE_H / 2) / ((SOURCE_H / 2) * travel)),
  };
};

export const buildCamera = (events: DemoEvent[]): CameraTracks => {
  const ev = events.filter(zooms).sort((a, b) => a.t - b.t);
  const runs: DemoEvent[][] = [];
  for (const e of ev) {
    const run = runs[runs.length - 1];
    const prev = run?.[run.length - 1];
    const gap = prev ? e.t - endOf(prev) : Infinity;
    const far = prev ? Math.hypot(e.x - prev.x, e.y - prev.y) > FAR : false;
    // a run continues through quick follow-ups nearby; a long pause, or a
    // jump across the screen with time to spare, starts a new one
    if (run && !prev?.breakAfter && gap < IDLE_GAP && !(far && gap > 1.1))
      run.push(e);
    else runs.push([e]);
  }

  const zoom: Key[] = [{ t: 0, v: 1 }];
  const nx: Key[] = [{ t: 0, v: 0 }];
  const ny: Key[] = [{ t: 0, v: 0 }];

  runs.forEach((run, i) => {
    const pts = run.flatMap((e) =>
      "x2" in e && e.x2 !== undefined
        ? [
            [e.x, e.y],
            [e.x2, e.y2 ?? e.y],
          ]
        : [[e.x, e.y]],
    );
    const xs = pts.map((p) => p[0]);
    const ys = pts.map((p) => p[1]);
    const w = Math.max(...xs) - Math.min(...xs) + FIT_MARGIN * 2;
    const h = Math.max(...ys) - Math.min(...ys) + FIT_MARGIN * 2;
    const fit = Math.min(SOURCE_W / w, SOURCE_H / h);
    const z =
      run.find((e) => e.zoom !== undefined)?.zoom ??
      Math.max(ZOOM_MIN, Math.min(ZOOM_MAX, fit));

    const start = run[0].t - leadOf(run[0]);
    zoom.push({ t: start, v: z });
    for (const e of run) {
      const t = e === run[0] ? start : e.t - leadOf(e);
      // follow a drag by aiming at its middle
      const p =
        "x2" in e && e.x2 !== undefined
          ? panTo((e.x + e.x2) / 2, (e.y + (e.y2 ?? e.y)) / 2, z)
          : panTo(e.x, e.y, z);
      nx.push({ t, v: p.nx });
      ny.push({ t, v: p.ny });
    }
    const last = Math.max(...run.map(endOf));
    const nextIn = runs[i + 1]
      ? runs[i + 1][0].t - leadOf(runs[i + 1][0])
      : Infinity;
    let out = last + (run[run.length - 1].hold ?? CAMERA_HOLD);
    if (out > nextIn - 0.6) {
      // next run comes too soon for a full zoom-out: dip out between them
      if (nextIn - last < 0.5) return;
      out = Math.max(last + 0.25, (last + nextIn) / 2 - 0.2);
    }
    zoom.push({ t: out, v: 1 });
    nx.push({ t: out, v: 0 });
    ny.push({ t: out, v: 0 });
  });
  const byTime = (a: Key, b: Key) => a.t - b.t;
  return { zoom: zoom.sort(byTime), nx: nx.sort(byTime), ny: ny.sort(byTime) };
};

export const cameraAt = (
  tracks: CameraTracks,
  frame: number,
  fps: number,
): Camera => ({
  zoom: springTrack(tracks.zoom, frame, fps, CAMERA_SPRING),
  nx: springTrack(tracks.nx, frame, fps, PAN_SPRING),
  ny: springTrack(tracks.ny, frame, fps, PAN_SPRING),
});

// ---- cursor -------------------------------------------------------------

type Waypoint = {
  /** time the cursor is at (x, y) */
  t: number;
  x: number;
  y: number;
  /** if set, the cursor travels in a straight line (pressed) until t2 */
  path?: [number, number, number][];
  /** hold each path point until the next instead of interpolating */
  step?: boolean;
};

export type CursorState = {
  x: number;
  y: number;
  opacity: number;
  pressed: number; // 0..1
  clicks: { t: number; x: number; y: number }[];
};

export type CursorTrack = {
  wps: Waypoint[];
  moves: { from: Waypoint; to: Waypoint; start: number; end: number }[];
  clicks: { t: number; x: number; y: number; t2?: number }[];
};

const travelTime = (d: number) =>
  Math.min(1.05, Math.max(0.42, 0.38 + d / 2600));

export const buildCursor = (events: DemoEvent[]): CursorTrack => {
  const ev = events.filter((e) => e.type !== "key").sort((a, b) => a.t - b.t);
  const wps: Waypoint[] = [];
  const clicks: CursorTrack["clicks"] = [];
  for (const e of ev) {
    if (e.type === "drag") {
      const path: [number, number, number][] = e.path ?? [
        [e.t, e.x, e.y],
        [e.t2, e.x2, e.y2],
      ];
      wps.push({ t: e.t - CURSOR_LEAD, x: e.x, y: e.y });
      wps.push({ t: e.t, x: e.x, y: e.y, path, step: e.step });
      clicks.push({ t: e.t, x: e.x, y: e.y, t2: e.t2 });
    } else if (e.type === "hover") {
      wps.push({ t: e.t, x: e.x, y: e.y });
    } else if (e.type === "move") {
      const [t0, x0, y0] = e.path[0];
      wps.push({ t: t0, x: x0, y: y0, path: e.path });
    } else {
      wps.push({ t: e.t - CURSOR_LEAD, x: e.x, y: e.y });
      wps.push({ t: e.t + 0.12, x: e.x, y: e.y });
      clicks.push({ t: e.t, x: e.x, y: e.y });
    }
  }

  // where the cursor rests at the very start: below-right of the first target
  if (wps.length) {
    const f = wps[0];
    wps.unshift({
      t: 0,
      x: Math.min(SOURCE_W - 200, f.x + 380),
      y: Math.min(SOURCE_H - 200, f.y + 300),
    });
  }

  const moves: CursorTrack["moves"] = [];
  for (let i = 1; i < wps.length; i++) {
    const a = wps[i - 1];
    const b = wps[i];
    const leave = a.path ? a.path[a.path.length - 1][0] : a.t;
    const ax = a.path ? a.path[a.path.length - 1][1] : a.x;
    const ay = a.path ? a.path[a.path.length - 1][2] : a.y;
    const d = Math.hypot(b.x - ax, b.y - ay);
    if (d < 1) continue;
    const dur = travelTime(d);
    const start = Math.max(leave + 0.05, b.t - dur);
    const end = Math.max(b.t, start + 0.12);
    moves.push({ from: { t: leave, x: ax, y: ay }, to: b, start, end });
  }
  return { wps, moves, clicks };
};

const glide = Easing.bezier(0.3, 0, 0.12, 1);

export const cursorAt = (track: CursorTrack, t: number): CursorState => {
  const { wps, moves, clicks } = track;
  if (!wps.length) return { x: 0, y: 0, opacity: 0, pressed: 0, clicks: [] };

  let x = wps[0].x;
  let y = wps[0].y;

  // last waypoint/drag reached by time t
  for (const w of wps) {
    if (w.t > t) break;
    x = w.x;
    y = w.y;
    if (w.path) {
      const p = w.path;
      if (t >= p[p.length - 1][0]) {
        x = p[p.length - 1][1];
        y = p[p.length - 1][2];
      } else {
        for (let k = 1; k < p.length; k++) {
          if (t <= p[k][0]) {
            const u =
              w.step && t < p[k][0]
                ? 0
                : (t - p[k - 1][0]) / Math.max(1e-6, p[k][0] - p[k - 1][0]);
            x = p[k - 1][1] + (p[k][1] - p[k - 1][1]) * u;
            y = p[k - 1][2] + (p[k][2] - p[k - 1][2]) * u;
            break;
          }
        }
      }
    }
  }

  // an in-flight glide overrides
  for (const m of moves) {
    if (t >= m.start && t < m.end) {
      const u = glide((t - m.start) / (m.end - m.start));
      const dx = m.to.x - m.from.x;
      const dy = m.to.y - m.from.y;
      const d = Math.hypot(dx, dy);
      // slight arc, like a wrist sweep
      const bow = Math.sin(Math.PI * u) * Math.min(70, d * 0.08);
      x = m.from.x + dx * u + (-dy / d) * bow;
      y = m.from.y + dy * u + (dx / d) * bow;
      break;
    }
  }

  // pressed: a short dip around each click, held through drags
  let pressed = 0;
  for (const c of clicks) {
    const end = c.t2 ?? c.t;
    if (t >= c.t - 0.06 && t <= end + 0.14) {
      pressed = Math.max(
        pressed,
        interpolate(
          t,
          [c.t - 0.06, c.t, end + 0.04, end + 0.14],
          [0, 1, 1, 0],
          {
            extrapolateLeft: "clamp",
            extrapolateRight: "clamp",
          },
        ),
      );
    }
  }

  // idle hiding: visible while moving or recently moved, fade around gaps
  let lastActive = -Infinity;
  let nextActive = Infinity;
  for (const m of moves) {
    if (m.start <= t) lastActive = Math.max(lastActive, m.end);
    if (m.start > t) nextActive = Math.min(nextActive, m.start);
    if (m.start <= t && t < m.end) lastActive = t;
  }
  for (const c of clicks) {
    const end = c.t2 ?? c.t;
    if (c.t <= t) lastActive = Math.max(lastActive, Math.min(end, t));
  }
  if (t < (moves[0]?.start ?? 0)) lastActive = 0; // visible at the start
  const sinceActive = t - lastActive;
  const fadeOut = interpolate(
    sinceActive,
    [CURSOR_IDLE_HIDE, CURSOR_IDLE_HIDE + 0.4],
    [1, 0],
    {
      extrapolateLeft: "clamp",
      extrapolateRight: "clamp",
    },
  );
  const fadeIn = interpolate(nextActive - t, [0, 0.3], [1, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  return {
    x,
    y,
    opacity: Math.max(fadeOut, fadeIn),
    pressed,
    clicks: clicks.filter((c) => t >= c.t && t < c.t + 0.7),
  };
};
