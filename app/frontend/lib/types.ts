// Shapes the REST API returns.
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
  /** device_id of the Caretaker that measures and waters it. */
  sensor_id: string | null;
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
  inspected_at: string | null;
  /** The latest inspection photo, for the map tile. */
  photo_url: string | null;
  /** Its Caretaker has a pump and is reporting, so it can be watered now. */
  pump_ready: boolean;
}

/** What a person enters when adding or editing a bed. */
export type BedInput = Pick<
  Bed,
  "crop" | "planted_on" | "plant_count" | "threshold_pct" | "water_seconds" | "auto_water" | "waypoint" | "sensor_id"
>;

export interface InspectedPlant {
  /** Polygons in image pixels; one per separate piece of the plant. */
  outline: [number, number][][];
  confidence: number;
}

export interface Inspection {
  id: number;
  bed_id: number;
  mission_id: number | null;
  ts: string;
  image_url: string | null;
  /** The photo's original file name. */
  source: string | null;
  /** Image size in pixels, the space plant outlines are in. */
  width: number | null;
  height: number | null;
  plant_count: number | null;
  plants: InspectedPlant[];
}

/** Picked from the Tello's state packets by the drone bridge. */
export interface DroneTelemetry {
  battery_pct: number;
  /** Above the takeoff point; 0 on the ground. */
  height_cm: number;
  flight_time_s: number;
}

/** An inspection flight to a bed, as the drone bridge reports it. */
export interface DroneMission {
  bed_id: number;
  /** The plant being inspected now. */
  plant_id: string | null;
  /** The drone inspector's state (NAVIGATE, PATTERN, LAND, ...); REQUESTED until it starts. */
  state: string;
  /** 0..1 over the current plant. */
  progress: number;
  /** False once it has finished, failed or been stopped. */
  active: boolean;
  success: boolean | null;
  error: string | null;
}

/** Whether the drone bridge is streaming (GET /api/drone/status). */
export interface DroneStatus {
  connected: boolean;
  /** Changes when the bridge reconnects. */
  connected_at: string | null;
  telemetry: DroneTelemetry | null;
  /** The current or last inspection flight. */
  mission: DroneMission | null;
  /** The backend runs on the drone simulator's garden (AEROBLOOM_SIM=1). */
  sim: boolean;
}

export type SimWeather = "normal" | "heatwave" | "drought" | "rainy";
export type Season = "spring" | "summer" | "autumn" | "winter";

/** What the dashboard sets for the simulated garden. */
export interface SimControls {
  /** Simulated seconds per real second; 0 pauses. */
  speed: number;
  weather: SimWeather;
  temp_offset_c: number;
  jump_to: Season | null;
  jump_id: number;
}

/** What the garden simulator (sim.caretaker) last reported. */
export interface SimState {
  /** Its local clock, which runs at `speed`. */
  sim_time: string;
  season: Season;
  air_temp_c: number;
  humidity_pct: number;
  light_lux: number;
  raining: boolean;
  rain_today_mm: number;
}

/** GET /api/sim */
export interface SimView {
  /** The backend runs in sim mode (AEROBLOOM_SIM=1). */
  enabled: boolean;
  controls: SimControls;
  state: SimState | null;
  reported_at: string | null;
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

export interface Schedule {
  mode: WateringMode;
  rules: {
    quiet_start: string;
    quiet_end: string;
    max_runs_per_day: number;
  };
  fixed: { time: string; days: number[] };
  flights: InspectionFlight[];
}

export type ScheduleUpdate = Partial<Pick<Schedule, "mode" | "rules" | "fixed" | "flights">>;
