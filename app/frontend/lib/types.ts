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
}

/** What a person enters when adding or editing a bed. */
export type BedInput = Pick<
  Bed,
  "crop" | "planted_on" | "plant_count" | "threshold_pct" | "water_seconds" | "auto_water" | "waypoint"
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

/** Whether the drone bridge is streaming (GET /api/drone/status). */
export interface DroneStatus {
  connected: boolean;
  /** Changes when the bridge reconnects. */
  connected_at: string | null;
  telemetry: DroneTelemetry | null;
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
