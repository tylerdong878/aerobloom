// Shapes shared by the REST API, the /ws live channel and the mock data.
// Timestamps are ISO 8601 strings in UTC.

export type BedStatus = "healthy" | "watch" | "needs_water";

export interface Bed {
  id: number;
  crop: string;
  planted_on: string | null;
  plant_count: number;
  threshold_pct: number;
  water_seconds: number;
  auto_water: boolean;
  /** The drone waypoint next to this bed, e.g. "bed_1". */
  waypoint: string | null;
  /** Cell in the garden map grid. */
  row: number;
  col: number;
  /** Bed center in the drone's map frame, metres. Null until mapped. */
  x_m: number | null;
  y_m: number | null;
}

/** A bed with its latest sensor reading and inspection (GET /api/beds). */
export interface BedSnapshot extends Bed {
  moisture_pct: number | null;
  light_lux: number | null;
  temp_c: number | null;
  humidity_pct: number | null;
  stress: number | null;
  inspected_at: string | null;
}

export type BedSettings = Pick<Bed, "threshold_pct" | "water_seconds" | "auto_water">;

/** What a person enters when adding or editing a bed. */
export type BedInput = Pick<
  Bed,
  "crop" | "planted_on" | "plant_count" | "threshold_pct" | "water_seconds" | "auto_water" | "waypoint"
>;

export interface Reading {
  ts: string;
  moisture_pct: number | null;
  light_lux: number | null;
  temp_c: number | null;
  humidity_pct: number | null;
}

export interface InspectedPlant {
  /** Polygons in image pixels; one per separate piece of the plant. */
  outline: [number, number][][];
  stress: number;
  confidence: number;
}

export interface Inspection {
  id: number;
  bed_id: number;
  mission_id: number | null;
  ts: string;
  stress: number;
  image_url: string | null;
  /** The photo's original file name. */
  source: string | null;
  /** Image size in pixels, the space plant outlines are in. */
  width: number | null;
  height: number | null;
  plant_count: number | null;
  plants: InspectedPlant[];
}

/** Whether SAM 3 is ready on the backend (GET /api/processing/status). */
export interface ModelStatus {
  signed_in: boolean;
  downloaded: boolean;
  loaded: boolean;
  device: string;
}

export type WateringTrigger = "schedule" | "drone" | "manual" | "sensor";

export interface WateringRun {
  id: number;
  bed_id: number;
  ts: string;
  trigger: WateringTrigger;
  seconds: number;
  liters: number;
  moisture_before: number | null;
  moisture_after: number | null;
}

export type MissionStatus =
  | "flying"
  | "paused"
  | "returning"
  | "landing"
  | "complete"
  | "aborted";

export type StopStatus = "done" | "current" | "pending" | "skipped";

export interface MissionStop {
  kind: "takeoff" | "bed" | "home";
  bed_id: number | null;
  label: string;
  status: StopStatus;
  note: string | null;
}

export interface Mission {
  id: number;
  name: string;
  started_at: string;
  ended_at: string | null;
  status: MissionStatus;
  battery_start: number;
  battery_end: number | null;
  stops: MissionStop[];
  /** 0 to 1 */
  progress: number;
  hover_s: number | null;
  hover_target_s: number;
}

export type MissionCommand = "pause" | "resume" | "return_home" | "land";

export interface Telemetry {
  ts: string;
  flying: boolean;
  battery_pct: number;
  alt_m: number;
  speed_mps: number;
  x_m: number;
  y_m: number;
  yaw_deg: number;
  pose_error_cm: number | null;
  wifi_dbm: number | null;
  board_temp_c: number | null;
  flight_time_s: number;
  fps: number | null;
  latency_ms: number | null;
}

export interface Detection {
  ts: string;
  bed_id: number;
  /** Normalised to the frame, 0 to 1. */
  bbox: { x: number; y: number; w: number; h: number };
  stress: number;
  label: string;
}

export interface LogLine {
  ts: string;
  source: string;
  message: string;
}

/** The Caretaker ESP32. Fields are null until that hardware reports them. */
export interface NodeStatus {
  device_id: string;
  heartbeat_at: string | null;
  pump: "idle" | "running" | null;
  pump_bed_id: number | null;
  reservoir_pct: number | null;
  battery_v: number | null;
  temp_c: number | null;
  humidity_pct: number | null;
  pressure_hpa: number | null;
}

export type EventType = "inspect" | "water" | "alert" | "flight";

export interface HistoryEvent {
  id: number;
  ts: string;
  type: EventType;
  bed_id: number | null;
  detail: string;
  result: string;
}

export interface EventPage {
  items: HistoryEvent[];
  next_cursor: string | null;
}

export type WateringMode = "smart" | "fixed";

export interface InspectionFlight {
  id: number;
  time: string;
  days: "daily" | "weekdays" | "weekends";
  scope: "all" | "flagged";
  active: boolean;
}

export interface WeekCell {
  bed_id: number;
  date: string;
  time: string;
  kind: "done" | "planned" | "drone";
}

export interface Schedule {
  mode: WateringMode;
  rules: {
    drone_flag_watering: boolean;
    drone_flag_stress: number;
    quiet_start: string;
    quiet_end: string;
    max_runs_per_day: number;
  };
  fixed: { time: string; days: number[] };
  flights: InspectionFlight[];
  /** Watering runs and planned runs for the current week, Monday first. */
  week_start: string;
  week: WeekCell[];
}

/** Dashboard numbers (GET /api/summary). */
export interface GardenSummary {
  water_today_l: number;
  waterings_today: number;
  last_inspection_at: string | null;
  next_flight: { at: string; scope: InspectionFlight["scope"] } | null;
}

export type ScheduleUpdate = Partial<Pick<Schedule, "mode" | "rules" | "fixed" | "flights">>;

export type LiveMessage =
  | { type: "telemetry"; data: Telemetry }
  | { type: "detection"; data: Detection | null }
  | { type: "log"; data: LogLine }
  | { type: "node"; data: NodeStatus }
  | { type: "event"; data: HistoryEvent }
  | { type: "mission"; data: Mission | null };
