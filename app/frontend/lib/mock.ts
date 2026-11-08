// A simulated garden for demos and frontend work without hardware. It builds 30 days of
// believable history, then keeps a mission, the pump and the live channel ticking.

import { ApiError } from "./errors";
import { fmtTime, isoDay } from "./format";
import { litersFor } from "./garden";
import { bedStatus, STATUS_LOOK } from "./status";
import type {
  Bed,
  BedInput,
  BedSnapshot,
  Detection,
  EventPage,
  EventType,
  GardenSummary,
  HistoryEvent,
  Inspection,
  LiveMessage,
  LogLine,
  Mission,
  MissionCommand,
  MissionStop,
  ModelStatus,
  NodeStatus,
  Reading,
  Schedule,
  ScheduleUpdate,
  Telemetry,
  WateringRun,
  WateringTrigger,
  WeekCell,
} from "./types";

/** Simulated inspections have a drawn canopy instead of a photo. */
const NO_PHOTO = { image_url: null, source: null, width: null, height: null, plant_count: null, plants: [] };

const MIN = 60_000;
const HOUR = 60 * MIN;
const DAY = 24 * HOUR;
const TICK_MS = 500;
const HOVER_S = 10;
const CRUISE_MPS = 0.45;
const DRAIN_PCT_S = 0.128;
const RESERVOIR_L = 12;
const MOISTURE_PER_S = 0.33;
const HOME = { x: -0.4, y: 3.4 };

const SEEDS = [
  { id: 1, crop: "Tomato", planted: "2026-09-14", plants: 3, moisture: 46, decay: 3.1, threshold: 30, seconds: 40, auto: true, bias: 0.09, shade: 1 },
  { id: 2, crop: "Basil", planted: "2026-09-20", plants: 4, moisture: 41, decay: 2.6, threshold: 32, seconds: 30, auto: true, bias: -0.04, shade: 1 },
  { id: 3, crop: "Tomato", planted: "2026-09-14", plants: 3, moisture: 22, decay: 2.7, threshold: 30, seconds: 40, auto: false, bias: 0, shade: 1 },
  { id: 4, crop: "Lettuce", planted: "2026-10-02", plants: 6, moisture: 58, decay: 3.4, threshold: 35, seconds: 40, auto: true, bias: 0, shade: 0.55 },
  { id: 5, crop: "Pepper", planted: "2026-09-18", plants: 2, moisture: 33, decay: 2.4, threshold: 30, seconds: 45, auto: true, bias: 0.05, shade: 1 },
  { id: 6, crop: "Cucumber", planted: "2026-09-25", plants: 2, moisture: 44, decay: 2.9, threshold: 32, seconds: 50, auto: true, bias: 0.04, shade: 1 },
];

function prng(seed: number) {
  return () => {
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));
const gridX = (col: number) => Math.round((0.6 + col * 1.4) * 10) / 10;
const gridY = (row: number) => Math.round((0.6 + row * 1.6) * 10) / 10;
const round1 = (v: number) => Math.round(v * 10) / 10;
const iso = (t: number) => new Date(t).toISOString();

function stressFor(moisture: number, seed: (typeof SEEDS)[number], noise: number) {
  return clamp(0.12 + Math.max(0, seed.threshold + 12 - moisture) * 0.035 + seed.bias + noise, 0.05, 0.95);
}

function climate(t: number, shade: number, rand: () => number) {
  const d = new Date(t);
  const h = d.getHours() + d.getMinutes() / 60;
  const sun = Math.max(0, Math.sin((Math.PI * (h - 6)) / 14));
  const wave = Math.sin(((h - 9) / 24) * 2 * Math.PI);
  return {
    light_lux: Math.round(950 * sun * shade * (0.85 + 0.15 * rand())),
    temp_c: round1(19 + 5.5 * wave + (rand() - 0.5) * 0.6),
    humidity_pct: Math.round(62 - 14 * wave + (rand() - 0.5) * 3),
  };
}

interface Sim {
  mission: Mission;
  phase: "takeoff" | "travel" | "hover" | "landing" | "idle";
  target: number;
  resumeTo: Mission["status"];
  pos: { x: number; y: number; alt: number; yaw: number };
  flightStart: number;
}

interface World {
  beds: Bed[];
  moisture: Map<number, number>;
  stress: Map<number, number>;
  inspectedAt: Map<number, number>;
  readings: Map<number, Reading[]>;
  inspections: Inspection[];
  runs: WateringRun[];
  events: HistoryEvent[];
  schedule: Omit<Schedule, "week" | "week_start">;
  sim: Sim;
  battery: number;
  log: LogLine[];
  detection: Detection | null;
  node: NodeStatus;
  pump: { bed: number; trigger: WateringTrigger; seconds: number; endsAt: number; before: number } | null;
  reservoirL: number;
  ids: { inspection: number; run: number; event: number; mission: number };
  rand: () => number;
  listeners: Set<(message: LiveMessage) => void>;
  lastTick: number;
}

let world: World | null = null;
let ticker: ReturnType<typeof setInterval> | null = null;

function getWorld() {
  world ??= createWorld(Date.now());
  return world;
}

function bedSeed(id: number) {
  return SEEDS.find((s) => s.id === id) ?? { ...SEEDS[0], id, bias: 0, shade: 1 };
}

function createWorld(now: number): World {
  const rand = prng(412);
  const beds: Bed[] = SEEDS.map((s) => {
    const row = Math.floor((s.id - 1) / 3);
    const col = (s.id - 1) % 3;
    return {
      id: s.id,
      crop: s.crop,
      planted_on: s.planted,
      plant_count: s.plants,
      threshold_pct: s.threshold,
      water_seconds: s.seconds,
      auto_water: s.auto,
      waypoint: `bed_${s.id}`,
      row,
      col,
      x_m: gridX(col),
      y_m: gridY(row),
    };
  });

  const readings = new Map<number, Reading[]>();
  const moistureAt = new Map<number, (t: number) => number>();
  const runs: Omit<WateringRun, "id">[] = [];
  const start = now - 30 * DAY;

  for (const seed of SEEDS) {
    // Walk backwards from today's value so the present is exact and the past is a
    // sawtooth of drying out and watering.
    let lastMorning = new Date(now).setHours(7, 10, 0, 0);
    if (lastMorning > now - 10 * MIN) lastMorning -= DAY;
    const forced =
      seed.id === 4
        ? { t: now - 20 * MIN, before: 39, trigger: "manual" as const }
        : seed.id === 1
          ? { t: lastMorning, before: 33, trigger: "schedule" as const }
          : null;
    const upper = seed.threshold + 12 + rand() * 3;
    const smooth: number[] = [];
    let m = seed.moisture;
    for (let t = now; t >= start; t -= HOUR) {
      smooth.push(m);
      const hour = new Date(t).getHours();
      if (forced && forced.t <= t && forced.t > t - HOUR) {
        runs.push({ bed_id: seed.id, ts: iso(forced.t), trigger: forced.trigger, seconds: seed.seconds, liters: litersFor(seed.seconds), moisture_before: forced.before, moisture_after: Math.round(m) });
        m = forced.before;
      } else if (hour === 7 && m > upper && (seed.auto || t < now - 7 * DAY)) {
        const jump = seed.seconds * MOISTURE_PER_S + rand() * 2;
        const at = new Date(t).setHours(7, 10, 0, 0);
        const trigger: WateringTrigger = !seed.auto ? "manual" : rand() < 0.18 ? "drone" : "schedule";
        const ts = trigger === "drone" ? at + 11 * HOUR : at;
        runs.push({ bed_id: seed.id, ts: iso(ts), trigger, seconds: seed.seconds, liters: litersFor(seed.seconds), moisture_before: Math.round(m - jump), moisture_after: Math.round(m) });
        m -= jump;
      }
      m += seed.decay / 24 + (rand() - 0.5) * 0.08;
    }
    smooth.reverse();
    const list = smooth.map((value, i) => {
      const t = start + i * HOUR;
      return { ts: iso(t), moisture_pct: round1(value + (rand() - 0.5) * 0.8), ...climate(t, seed.shade, rand) };
    });
    list[list.length - 1].moisture_pct = seed.moisture;
    readings.set(seed.id, list);
    moistureAt.set(seed.id, (t) => {
      const i = clamp(Math.round((t - start) / HOUR), 0, smooth.length - 1);
      return smooth[i];
    });
  }

  // Inspection flights at 07:00 and 18:00. The current mission started 3.5 min ago.
  const missionStart = now - 210 * 1000;
  const inspections: Omit<Inspection, "id">[] = [];
  const events: Omit<HistoryEvent, "id">[] = [];
  const slots: number[] = [];
  for (let d = 30; d >= 0; d--) {
    for (const hour of [7, 18]) {
      const t = new Date(now - d * DAY).setHours(hour, 0, 0, 0);
      if (t < missionStart - 20 * MIN && t > start) slots.push(t);
    }
  }
  const missionIdNow = 412;
  const lastStatus = new Map<number, string | null>();
  slots.forEach((slot, index) => {
    const missionId = missionIdNow - (slots.length - index);
    const recent = slot > now - 7 * DAY;
    SEEDS.forEach((seed, i) => {
      const t = slot + (2 + i * 1.3) * MIN;
      const m = moistureAt.get(seed.id)!(t);
      const stress = round2(stressFor(m, seed, (rand() - 0.5) * 0.06));
      inspections.push({ bed_id: seed.id, mission_id: missionId, ts: iso(t), stress, ...NO_PHOTO });
      const status = bedStatus({ moisture_pct: m, stress, threshold_pct: seed.threshold });
      if (!recent) {
        lastStatus.set(seed.id, status);
        return;
      }
      const result = status === "needs_water" ? "Flagged" : status === "watch" ? "Watching" : "Healthy";
      events.push({ ts: iso(t), type: "inspect", bed_id: seed.id, detail: `Image captured, stress ${stress.toFixed(2)}`, result });
      if (status !== lastStatus.get(seed.id) && status !== "healthy" && status !== null) {
        const resolved = slot < now - DAY;
        events.push(
          status === "needs_water"
            ? { ts: iso(t + 20_000), type: "alert", bed_id: seed.id, detail: `Low moisture (${Math.round(m)}%) and leaf stress ${stress.toFixed(2)}`, result: resolved ? "Resolved" : "Open" }
            : { ts: iso(t + 20_000), type: "alert", bed_id: seed.id, detail: "Leaf color shift detected", result: "Watching" },
        );
      }
      lastStatus.set(seed.id, status);
    });
    if (recent) {
      const minutes = 8 + Math.round(rand() * 3);
      events.push({ ts: iso(slot + minutes * MIN), type: "flight", bed_id: null, detail: `Mission #${pad(missionId)} landed, ${SEEDS.length} beds, ${minutes} min`, result: "Complete" });
    }
  });

  const recentRuns = runs.filter((r) => Date.parse(r.ts) > now - 7 * DAY);
  for (const r of recentRuns) events.push(waterEvent(r));
  events.push({ ts: iso(missionStart), type: "flight", bed_id: null, detail: `Mission #${pad(missionIdNow)} takeoff, battery 98%`, result: "In progress" });
  [0.21, 0.18].forEach((s, i) =>
    events.push({ ts: iso(missionStart + (60 + i * 55) * 1000), type: "inspect", bed_id: i + 1, detail: `Image captured, stress ${s.toFixed(2)}`, result: "Healthy" }),
  );

  const sortedRuns = runs.sort((a, b) => a.ts.localeCompare(b.ts)).map((r, i) => ({ ...r, id: i + 1 }));
  const sortedInspections = inspections.sort((a, b) => a.ts.localeCompare(b.ts)).map((r, i) => ({ ...r, id: i + 1 }));
  const sortedEvents = events.sort((a, b) => a.ts.localeCompare(b.ts)).map((e, i) => ({ ...e, id: i + 1 })).reverse();

  const moisture = new Map(SEEDS.map((s) => [s.id, s.moisture]));
  const stress = new Map<number, number>();
  const inspectedAt = new Map<number, number>();
  for (const ins of sortedInspections) {
    stress.set(ins.bed_id, ins.stress);
    inspectedAt.set(ins.bed_id, Date.parse(ins.ts));
  }

  // Beds 1 and 2 were inspected earlier in this mission.
  const first = sortedInspections.length + 1;
  const thisMission: Inspection[] = [1, 2].map((id, i) => ({
    id: first + i,
    bed_id: id,
    mission_id: missionIdNow,
    ts: iso(missionStart + (60 + i * 55) * 1000),
    stress: id === 1 ? 0.21 : 0.18,
    ...NO_PHOTO,
  }));
  thisMission.forEach((ins) => {
    stress.set(ins.bed_id, ins.stress);
    inspectedAt.set(ins.bed_id, Date.parse(ins.ts));
  });
  stress.set(3, 0.82);
  stress.set(5, 0.48);

  const bed3 = beds[2];
  const stops: MissionStop[] = [
    { kind: "takeoff", bed_id: null, label: "Takeoff from home pad", status: "done", note: fmtTime(missionStart) },
    ...beds.map((b): MissionStop => ({
      kind: "bed",
      bed_id: b.id,
      label: `Bed ${b.id} · ${b.crop}`,
      status: b.id < 3 ? "done" : b.id === 3 ? "current" : "pending",
      note: b.id < 3 ? "healthy" : b.id === 3 ? "scanning" : b.id === 4 ? "next" : null,
    })),
    { kind: "home", bed_id: null, label: "Return to home pad", status: "pending", note: null },
  ];

  const log: LogLine[] = [
    { ts: iso(missionStart + 200_000), source: "bed_3", message: "arrived, hovering at 1.2 m" },
    { ts: iso(missionStart + 198_000), source: "nav", message: "localized on the garden map, error 3.8 cm" },
    { ts: iso(missionStart + 115_000), source: "bed_2", message: "health ok, stress 0.18, image saved" },
    { ts: iso(missionStart + 60_000), source: "bed_1", message: "health ok, stress 0.21, image saved" },
    { ts: iso(missionStart), source: "sys", message: "takeoff, battery 98%" },
  ];

  return {
    beds,
    moisture,
    stress,
    inspectedAt,
    readings,
    inspections: [...sortedInspections, ...thisMission],
    runs: sortedRuns,
    events: sortedEvents,
    schedule: {
      mode: "smart",
      rules: { drone_flag_watering: true, drone_flag_stress: 0.7, quiet_start: "22:00", quiet_end: "06:00", max_runs_per_day: 3 },
      fixed: { time: "07:00", days: [1, 3, 5, 0] },
      flights: [
        { id: 1, time: "07:00", days: "daily", scope: "all", active: true },
        { id: 2, time: "18:00", days: "daily", scope: "all", active: true },
        { id: 3, time: "12:30", days: "weekdays", scope: "flagged", active: false },
      ],
    },
    sim: {
      mission: {
        id: missionIdNow,
        name: "Full garden sweep",
        started_at: iso(missionStart),
        ended_at: null,
        status: "flying",
        battery_start: 98,
        battery_end: null,
        stops,
        progress: 0,
        hover_s: 6,
        hover_target_s: HOVER_S,
      },
      phase: "hover",
      target: 3,
      resumeTo: "flying",
      pos: { x: bed3.x_m!, y: bed3.y_m!, alt: 1.2, yaw: 92 },
      flightStart: missionStart,
    },
    battery: 98 - 210 * DRAIN_PCT_S,
    log,
    detection: null,
    node: {
      device_id: "caretaker-01",
      heartbeat_at: iso(now - 4000),
      pump: "idle",
      pump_bed_id: null,
      reservoir_pct: 68,
      battery_v: 12.9,
      temp_c: 24,
      humidity_pct: 50,
      pressure_hpa: 1013,
    },
    pump: null,
    reservoirL: RESERVOIR_L * 0.68,
    ids: { inspection: first + 2, run: sortedRuns.length + 1, event: sortedEvents.length + 1, mission: missionIdNow },
    rand,
    listeners: new Set(),
    lastTick: now,
  };
}

function round2(v: number) {
  return Math.round(v * 100) / 100;
}

function pad(id: number) {
  return String(id).padStart(4, "0");
}

function waterEvent(r: Omit<WateringRun, "id">): Omit<HistoryEvent, "id"> {
  const what = { schedule: "Scheduled", drone: "Drone flag,", manual: "Manual", sensor: "Sensor trigger," }[r.trigger];
  return {
    ts: r.ts,
    type: "water",
    bed_id: r.bed_id,
    detail: `${what} ${r.seconds} s run, ${r.liters.toFixed(2)} L`,
    result: r.moisture_before !== null && r.moisture_after !== null ? `${r.moisture_before}% → ${r.moisture_after}%` : "Done",
  };
}

// ---------------------------------------------------------------- live simulation

function emit(w: World, message: LiveMessage) {
  for (const listener of w.listeners) listener(message);
}

function addLog(w: World, source: string, message: string) {
  const line = { ts: iso(Date.now()), source, message };
  w.log.unshift(line);
  w.log.length = Math.min(w.log.length, 200);
  emit(w, { type: "log", data: line });
}

function addEvent(w: World, event: Omit<HistoryEvent, "id" | "ts"> & { ts?: string }) {
  const full = { ts: iso(Date.now()), ...event, id: w.ids.event++ };
  w.events.unshift(full);
  emit(w, { type: "event", data: full });
}

function stopPoint(w: World, stop: MissionStop) {
  if (stop.kind === "bed") {
    const bed = w.beds.find((b) => b.id === stop.bed_id)!;
    return { x: bed.x_m ?? gridX(bed.col), y: bed.y_m ?? gridY(bed.row) };
  }
  return HOME;
}

function quietHours(w: World) {
  const h = new Date().getHours();
  const [qs] = w.schedule.rules.quiet_start.split(":").map(Number);
  const [qe] = w.schedule.rules.quiet_end.split(":").map(Number);
  return qs > qe ? h >= qs || h < qe : h >= qs && h < qe;
}

function startPump(w: World, bedId: number, seconds: number, trigger: WateringTrigger) {
  const bed = w.beds.find((b) => b.id === bedId)!;
  w.pump = { bed: bedId, trigger, seconds, endsAt: Date.now() + seconds * 1000, before: Math.round(w.moisture.get(bedId)!) };
  addLog(w, "node", `pump on, bed ${bedId} (${bed.crop}) for ${seconds} s`);
}

function finishPump(w: World) {
  const p = w.pump!;
  w.pump = null;
  const after = clamp(w.moisture.get(p.bed)! + p.seconds * MOISTURE_PER_S, 0, 80);
  w.moisture.set(p.bed, after);
  const liters = litersFor(p.seconds);
  w.reservoirL = Math.max(0, w.reservoirL - liters);
  const run: WateringRun = { id: w.ids.run++, bed_id: p.bed, ts: iso(Date.now()), trigger: p.trigger, seconds: p.seconds, liters, moisture_before: p.before, moisture_after: Math.round(after) };
  w.runs.push(run);
  const seed = bedSeed(p.bed);
  w.readings.get(p.bed)!.push({ ts: run.ts, moisture_pct: round1(after), ...climate(Date.now(), seed.shade, w.rand) });
  addEvent(w, waterEvent(run));
  addLog(w, "node", `pump off, bed ${p.bed} at ${Math.round(after)}%`);
}

function completeInspection(w: World, stop: MissionStop) {
  const id = stop.bed_id!;
  const bed = w.beds.find((b) => b.id === id)!;
  const moisture = w.moisture.get(id)!;
  const stress = id === 3 ? 0.82 : round2(stressFor(moisture, bedSeed(id), (w.rand() - 0.5) * 0.04));
  const now = Date.now();
  w.stress.set(id, stress);
  w.inspectedAt.set(id, now);
  w.inspections.push({ id: w.ids.inspection++, bed_id: id, mission_id: w.sim.mission.id, ts: iso(now), stress, ...NO_PHOTO });
  const status = bedStatus({ moisture_pct: moisture, stress, threshold_pct: bed.threshold_pct })!;
  const result = status === "needs_water" ? "Flagged" : status === "watch" ? "Watching" : "Healthy";
  stop.status = "done";
  stop.note = status === "healthy" ? "healthy" : STATUS_LOOK[status].label.toLowerCase();
  addEvent(w, { type: "inspect", bed_id: id, detail: `Image captured, stress ${stress.toFixed(2)}`, result });
  if (status === "needs_water") {
    addLog(w, `bed_${id}`, `flagged, stress ${stress.toFixed(2)}, moisture ${Math.round(moisture)}%`);
    addEvent(w, { type: "alert", bed_id: id, detail: `Low moisture (${Math.round(moisture)}%) and leaf stress ${stress.toFixed(2)}`, result: "Open" });
    const rules = w.schedule.rules;
    if (rules.drone_flag_watering && stress > rules.drone_flag_stress && !w.pump) {
      if (quietHours(w)) addLog(w, "node", `quiet hours, watering for bed ${id} deferred`);
      else startPump(w, id, bed.water_seconds, "drone");
    }
  } else {
    addLog(w, `bed_${id}`, `health ${status === "healthy" ? "ok" : "watch"}, stress ${stress.toFixed(2)}, image saved`);
  }
}

function advance(w: World, dt: number) {
  const sim = w.sim;
  const m = sim.mission;
  const active = m.status !== "complete" && m.status !== "aborted";
  const moving = active && m.status !== "paused";

  if (active) w.battery = Math.max(0, w.battery - DRAIN_PCT_S * dt);
  else w.battery = Math.min(100, w.battery + 0.05 * dt);

  if (moving) {
    const stop = m.stops[sim.target];
    if (sim.phase === "takeoff") {
      sim.pos.alt = Math.min(1.2, sim.pos.alt + 0.6 * dt);
      if (sim.pos.alt >= 1.2) {
        stop.status = "done";
        sim.target += 1;
        m.stops[sim.target].status = "current";
        sim.phase = "travel";
      }
    } else if (sim.phase === "travel") {
      const goal = stopPoint(w, stop);
      const dx = goal.x - sim.pos.x;
      const dy = goal.y - sim.pos.y;
      const dist = Math.hypot(dx, dy);
      const step = CRUISE_MPS * dt;
      if (dist > 0.01) sim.pos.yaw = (Math.atan2(dx, -dy) * 180) / Math.PI;
      if (dist <= step) {
        sim.pos.x = goal.x;
        sim.pos.y = goal.y;
        if (stop.kind === "bed") {
          sim.phase = "hover";
          m.hover_s = 0;
          stop.note = "scanning";
          addLog(w, `bed_${stop.bed_id}`, "arrived, hovering at 1.2 m");
        } else {
          sim.phase = "landing";
          m.status = "landing";
          addLog(w, "sys", "over home pad, landing");
        }
      } else {
        sim.pos.x += (dx / dist) * step;
        sim.pos.y += (dy / dist) * step;
      }
    } else if (sim.phase === "hover") {
      m.hover_s = Math.min(HOVER_S, (m.hover_s ?? 0) + dt);
      if (m.hover_s >= HOVER_S) {
        completeInspection(w, stop);
        m.hover_s = null;
        sim.target += 1;
        const next = m.stops[sim.target];
        next.status = "current";
        const after = m.stops[sim.target + 1];
        if (after && after.status === "pending" && after.kind === "bed") after.note = "next";
        if (next.kind === "home") m.status = "returning";
        sim.phase = "travel";
      }
    } else if (sim.phase === "landing") {
      sim.pos.alt = Math.max(0, sim.pos.alt - 0.5 * dt);
      if (sim.pos.alt === 0) {
        const atHome = Math.hypot(sim.pos.x - HOME.x, sim.pos.y - HOME.y) < 0.1;
        m.status = atHome ? "complete" : "aborted";
        m.ended_at = iso(Date.now());
        m.battery_end = Math.round(w.battery);
        m.hover_s = null;
        for (const s of m.stops) if (s.status === "current") s.status = "done";
        sim.phase = "idle";
        const minutes = Math.max(1, Math.round((Date.now() - sim.flightStart) / MIN));
        const inspected = m.stops.filter((s) => s.kind === "bed" && s.status === "done").length;
        addLog(w, "sys", `landed${atHome ? "" : " in place"}, battery ${Math.round(w.battery)}%`);
        addEvent(w, { type: "flight", bed_id: null, detail: `Mission #${pad(m.id)} landed, ${inspected} beds, ${minutes} min`, result: atHome ? "Complete" : "Landed early" });
      }
    }

    if (m.status === "flying" && w.battery < 20) {
      addLog(w, "sys", "battery under 20%, returning home");
      command(w, "return_home");
    }
  }

  const beds = m.stops.filter((s) => s.kind === "bed");
  const done = beds.filter((s) => s.status === "done" || s.status === "skipped").length;
  const hoverPart = sim.phase === "hover" ? (m.hover_s ?? 0) / HOVER_S : 0;
  m.progress = active ? clamp((done + hoverPart) / Math.max(1, beds.length), 0, 1) : 1;

  if (sim.phase === "hover" && moving) {
    const stop = m.stops[sim.target];
    const id = stop.bed_id!;
    const moisture = w.moisture.get(id)!;
    const stress = w.stress.get(id) ?? 0.2;
    const bed = w.beds.find((b) => b.id === id)!;
    const jitter = () => (w.rand() - 0.5) * 0.012;
    w.detection = {
      ts: iso(Date.now()),
      bed_id: id,
      bbox: { x: 0.31 + jitter(), y: 0.22 + jitter(), w: 0.38, h: 0.54 },
      stress,
      label: moisture < bed.threshold_pct ? "low moisture" : stress >= 0.4 ? "leaf stress" : "healthy",
    };
  } else if (sim.phase !== "hover") {
    w.detection = null;
  }
}

function command(w: World, cmd: MissionCommand) {
  const sim = w.sim;
  const m = sim.mission;
  if (m.status === "complete" || m.status === "aborted") throw new Error("No mission is running.");
  if (cmd === "pause") {
    if (m.status === "paused" || m.status === "landing") return;
    sim.resumeTo = m.status;
    m.status = "paused";
    addLog(w, "sys", "paused, holding position");
  } else if (cmd === "resume") {
    if (m.status !== "paused") return;
    m.status = sim.resumeTo;
    addLog(w, "sys", "resumed");
  } else if (cmd === "return_home") {
    for (const s of m.stops) {
      if (s.kind === "bed" && (s.status === "pending" || s.status === "current")) {
        s.status = "skipped";
        s.note = "skipped";
      }
    }
    const home = m.stops.length - 1;
    m.stops[home].status = "current";
    sim.target = home;
    sim.phase = "travel";
    m.hover_s = null;
    m.status = "returning";
    addLog(w, "sys", "returning to home pad");
  } else if (cmd === "land") {
    for (const s of m.stops) {
      if (s.status === "pending" || s.status === "current") {
        s.status = "skipped";
        s.note = "skipped";
      }
    }
    sim.phase = "landing";
    m.hover_s = null;
    m.status = "landing";
    addLog(w, "sys", "landing now");
  }
  broadcast(w);
}

function telemetry(w: World): Telemetry {
  const sim = w.sim;
  const active = sim.phase !== "idle";
  const r = w.rand;
  const travelling = sim.phase === "travel" && sim.mission.status !== "paused";
  return {
    ts: iso(Date.now()),
    flying: active,
    battery_pct: Math.round(w.battery * 10) / 10,
    alt_m: round1(sim.pos.alt + (active ? (r() - 0.5) * 0.04 : 0)),
    speed_mps: travelling ? round1(CRUISE_MPS + (r() - 0.5) * 0.05) : 0,
    x_m: Math.round((sim.pos.x + (active ? (r() - 0.5) * 0.02 : 0)) * 100) / 100,
    y_m: Math.round((sim.pos.y + (active ? (r() - 0.5) * 0.02 : 0)) * 100) / 100,
    yaw_deg: Math.round(((sim.pos.yaw % 360) + 360) % 360),
    pose_error_cm: active ? round1(3.4 + r() * 1.2) : null,
    wifi_dbm: Math.round(-54 + (r() - 0.5) * 6),
    board_temp_c: Math.round(active ? 57 + r() * 2 : 44),
    flight_time_s: active ? (Date.now() - sim.flightStart) / 1000 : 0,
    fps: active ? 28 : null,
    latency_ms: active ? Math.round(130 + r() * 25) : null,
  };
}

function broadcast(w: World) {
  emit(w, { type: "telemetry", data: telemetry(w) });
  emit(w, { type: "mission", data: structuredClone(w.sim.mission) });
  emit(w, { type: "detection", data: w.detection });
  emit(w, { type: "node", data: { ...w.node } });
}

function tick() {
  const w = getWorld();
  const now = Date.now();
  const dt = Math.min(2, (now - w.lastTick) / 1000);
  w.lastTick = now;
  advance(w, dt);
  if (w.pump && now >= w.pump.endsAt) finishPump(w);
  if (now - Date.parse(w.node.heartbeat_at!) >= 5000) {
    const c = climate(now, 1, w.rand);
    w.node = { ...w.node, heartbeat_at: iso(now), temp_c: c.temp_c, humidity_pct: c.humidity_pct, battery_v: round1(12.8 + w.rand() * 0.2) };
  }
  w.node = {
    ...w.node,
    pump: w.pump ? "running" : "idle",
    pump_bed_id: w.pump?.bed ?? null,
    reservoir_pct: Math.round((w.reservoirL / RESERVOIR_L) * 100),
  };
  broadcast(w);
}

export function subscribeMock(listener: (message: LiveMessage) => void) {
  const w = getWorld();
  w.listeners.add(listener);
  for (const line of [...w.log].reverse()) listener({ type: "log", data: line });
  ticker ??= setInterval(tick, TICK_MS);
  tick();
  return () => {
    w.listeners.delete(listener);
    if (!w.listeners.size && ticker) {
      clearInterval(ticker);
      ticker = null;
    }
  };
}

// ---------------------------------------------------------------- REST stand-ins

const wait = () => new Promise((resolve) => setTimeout(resolve, 120 + Math.random() * 180));

function snapshot(w: World, bed: Bed): BedSnapshot {
  const latest = w.readings.get(bed.id)!.at(-1)!;
  const inspected = w.inspectedAt.get(bed.id);
  return {
    ...bed,
    moisture_pct: Math.round(w.moisture.get(bed.id)!),
    light_lux: latest.light_lux,
    temp_c: latest.temp_c,
    humidity_pct: latest.humidity_pct,
    stress: w.stress.get(bed.id) ?? null,
    inspected_at: inspected ? iso(inspected) : null,
  };
}

function findBed(w: World, id: number) {
  const bed = w.beds.find((b) => b.id === id);
  if (!bed) throw new Error(`Bed ${id} not found`);
  return bed;
}

export const mockApi = {
  async listBeds(): Promise<BedSnapshot[]> {
    await wait();
    const w = getWorld();
    return w.beds.map((b) => snapshot(w, b));
  },

  async getBed(id: number): Promise<BedSnapshot> {
    await wait();
    const w = getWorld();
    return snapshot(w, findBed(w, id));
  },

  async updateBed(id: number, patch: Partial<BedInput>): Promise<BedSnapshot> {
    await wait();
    const w = getWorld();
    const bed = findBed(w, id);
    Object.assign(bed, patch);
    return snapshot(w, bed);
  },

  async createBed(input: BedInput): Promise<BedSnapshot> {
    await wait();
    const w = getWorld();
    const taken = new Set(w.beds.map((b) => `${b.row},${b.col}`));
    let slot = 0;
    while (taken.has(`${Math.floor(slot / 3)},${slot % 3}`)) slot++;
    const id = Math.max(0, ...w.beds.map((b) => b.id)) + 1;
    const row = Math.floor(slot / 3);
    const col = slot % 3;
    const bed: Bed = { ...input, id, row, col, x_m: gridX(col), y_m: gridY(row) };
    w.beds.push(bed);
    w.moisture.set(id, 45);
    w.readings.set(id, [{ ts: iso(Date.now()), moisture_pct: 45, ...climate(Date.now(), 1, w.rand) }]);
    return snapshot(w, bed);
  },

  async deleteBed(id: number): Promise<void> {
    await wait();
    const w = getWorld();
    findBed(w, id);
    w.beds = w.beds.filter((b) => b.id !== id);
  },

  async getReadings(id: number, days: number): Promise<Reading[]> {
    await wait();
    const w = getWorld();
    findBed(w, id);
    const since = Date.now() - days * DAY;
    const step = days > 7 ? 3 : 1;
    const list = w.readings.get(id)!.filter((r) => Date.parse(r.ts) >= since);
    return list.filter((_, i) => i % step === 0 || i === list.length - 1);
  },

  async getInspections(id: number, limit = 8): Promise<Inspection[]> {
    await wait();
    return getWorld().inspections.filter((i) => i.bed_id === id).slice(-limit).reverse();
  },

  async getInspectionsSince(id: number, days: number): Promise<Inspection[]> {
    await wait();
    const since = Date.now() - days * DAY;
    return getWorld().inspections.filter((i) => i.bed_id === id && Date.parse(i.ts) >= since);
  },

  async uploadInspection(): Promise<Inspection> {
    throw new ApiError("Photo analysis runs SAM 3 on the backend. Switch to Live to try it.", "failed");
  },

  async deleteInspection(id: number): Promise<void> {
    await wait();
    const w = getWorld();
    w.inspections = w.inspections.filter((i) => i.id !== id);
  },

  async getModelStatus(): Promise<ModelStatus> {
    return { signed_in: true, downloaded: true, loaded: true, device: "cuda" };
  },

  async getWateringRuns(id: number, days = 30): Promise<WateringRun[]> {
    await wait();
    const since = Date.now() - days * DAY;
    return getWorld().runs.filter((r) => r.bed_id === id && Date.parse(r.ts) >= since).reverse();
  },

  async getMission(): Promise<Mission | null> {
    await wait();
    return structuredClone(getWorld().sim.mission);
  },

  async startMission(bedIds?: number[]): Promise<Mission> {
    await wait();
    const w = getWorld();
    const sim = w.sim;
    if (sim.phase !== "idle") throw new Error("A mission is already running.");
    const beds = w.beds.filter((b) => !bedIds?.length || bedIds.includes(b.id));
    const now = Date.now();
    w.battery = Math.max(w.battery, 96);
    sim.mission = {
      id: ++w.ids.mission,
      name: beds.length === w.beds.length ? "Full garden sweep" : `${beds.length} bed${beds.length === 1 ? "" : "s"}`,
      started_at: iso(now),
      ended_at: null,
      status: "flying",
      battery_start: Math.round(w.battery),
      battery_end: null,
      stops: [
        { kind: "takeoff", bed_id: null, label: "Takeoff from home pad", status: "current", note: fmtTime(now) },
        ...beds.map((b, i): MissionStop => ({ kind: "bed", bed_id: b.id, label: `Bed ${b.id} · ${b.crop}`, status: "pending", note: i === 0 ? "next" : null })),
        { kind: "home", bed_id: null, label: "Return to home pad", status: "pending", note: null },
      ],
      progress: 0,
      hover_s: null,
      hover_target_s: HOVER_S,
    };
    sim.phase = "takeoff";
    sim.target = 0;
    sim.pos = { x: HOME.x, y: HOME.y, alt: 0, yaw: 0 };
    sim.flightStart = now;
    addLog(w, "sys", `takeoff, battery ${Math.round(w.battery)}%`);
    addEvent(w, { type: "flight", bed_id: null, detail: `Mission #${pad(sim.mission.id)} takeoff, battery ${Math.round(w.battery)}%`, result: "In progress" });
    broadcast(w);
    return structuredClone(sim.mission);
  },

  async missionCommand(id: number, cmd: MissionCommand): Promise<Mission> {
    await wait();
    const w = getWorld();
    if (w.sim.mission.id !== id) throw new Error("That mission is no longer running.");
    command(w, cmd);
    return structuredClone(w.sim.mission);
  },

  async water(bedId: number, seconds: number): Promise<void> {
    await wait();
    const w = getWorld();
    findBed(w, bedId);
    if (w.pump) throw new Error(`The pump is busy watering Bed ${w.pump.bed}.`);
    if ((w.reservoirL / RESERVOIR_L) * 100 < 10) throw new Error("The reservoir is under 10%.");
    startPump(w, bedId, seconds, "manual");
    tick();
  },

  async getSchedule(): Promise<Schedule> {
    await wait();
    return buildSchedule(getWorld());
  },

  async updateSchedule(patch: ScheduleUpdate): Promise<Schedule> {
    await wait();
    const w = getWorld();
    w.schedule = structuredClone({ ...w.schedule, ...patch });
    return buildSchedule(w);
  },

  async getEvents(params: { type?: EventType; bed?: number; cursor?: string; limit?: number }): Promise<EventPage> {
    await wait();
    const all = filterEvents(getWorld(), params);
    const start = params.cursor ? Number(params.cursor) : 0;
    const limit = params.limit ?? 25;
    const items = all.slice(start, start + limit);
    return { items, next_cursor: start + limit < all.length ? String(start + limit) : null };
  },

  eventsCsv(params: { type?: EventType }) {
    const rows = filterEvents(getWorld(), params).map((e) =>
      [e.ts, e.type, e.bed_id ?? "", e.detail, e.result].map((v) => `"${String(v).replaceAll('"', '""')}"`).join(","),
    );
    return ["ts,type,bed_id,detail,result", ...rows].join("\n");
  },

  async getSummary(): Promise<GardenSummary> {
    await wait();
    const w = getWorld();
    const midnight = new Date().setHours(0, 0, 0, 0);
    const today = w.runs.filter((r) => Date.parse(r.ts) >= midnight);
    const last = Math.max(0, ...w.inspectedAt.values());
    return {
      water_today_l: today.reduce((sum, r) => sum + r.liters, 0),
      waterings_today: today.length,
      last_inspection_at: last ? iso(last) : null,
      next_flight: nextFlight(w.schedule.flights),
    };
  },

  async getNode(): Promise<NodeStatus> {
    await wait();
    return { ...getWorld().node };
  },
};

function nextFlight(flights: Schedule["flights"]): GardenSummary["next_flight"] {
  const now = Date.now();
  let best: GardenSummary["next_flight"] = null;
  for (const f of flights.filter((x) => x.active)) {
    const [h, m] = f.time.split(":").map(Number);
    for (let d = 0; d < 8; d++) {
      const at = new Date(now + d * DAY);
      at.setHours(h, m, 0, 0);
      const day = at.getDay();
      const ok = f.days === "daily" || (f.days === "weekdays" ? day > 0 && day < 6 : day === 0 || day === 6);
      if (at.getTime() > now && ok) {
        if (!best || at.getTime() < Date.parse(best.at)) best = { at: iso(at.getTime()), scope: f.scope };
        break;
      }
    }
  }
  return best;
}

function filterEvents(w: World, params: { type?: EventType; bed?: number }) {
  return w.events.filter((e) => (!params.type || e.type === params.type) && (!params.bed || e.bed_id === params.bed));
}

function buildSchedule(w: World): Schedule {
  const now = new Date();
  const monday = new Date(now);
  monday.setHours(0, 0, 0, 0);
  monday.setDate(monday.getDate() - ((monday.getDay() + 6) % 7));
  const weekStart = monday.getTime();
  const week: WeekCell[] = w.runs
    .filter((r) => Date.parse(r.ts) >= weekStart)
    .map((r) => ({ bed_id: r.bed_id, date: isoDay(r.ts), time: fmtTime(r.ts), kind: r.trigger === "drone" ? "drone" : "done" }));

  for (let d = 0; d < 7; d++) {
    const day = new Date(weekStart + d * DAY + 12 * HOUR);
    if (isoDay(day) <= isoDay(now)) continue;
    const daysAhead = Math.round((day.getTime() - now.getTime()) / DAY);
    for (const bed of w.beds) {
      if (w.schedule.mode === "fixed") {
        if (w.schedule.fixed.days.includes(day.getDay())) {
          week.push({ bed_id: bed.id, date: isoDay(day), time: w.schedule.fixed.time, kind: "planned" });
        }
      } else if (bed.auto_water) {
        const projected = w.moisture.get(bed.id)! - bedSeed(bed.id).decay * daysAhead;
        const plannedAlready = week.some((c) => c.bed_id === bed.id && c.kind === "planned");
        if (projected < bed.threshold_pct + 2 && !plannedAlready) {
          week.push({ bed_id: bed.id, date: isoDay(day), time: "07:10", kind: "planned" });
        }
      }
    }
  }
  return { ...structuredClone(w.schedule), week_start: isoDay(weekStart), week };
}
