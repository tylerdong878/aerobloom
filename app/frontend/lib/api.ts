// Every REST call the app makes goes through here. In demo mode (lib/mode.ts) the calls
// are answered by the simulated garden in lib/mock.ts instead of the FastAPI backend.

import { monitoringLatestReading } from "./client";
import { ApiError } from "./errors";
import { mockApi } from "./mock";
import { isDemo } from "./mode";
import type {
  BedInput,
  BedSnapshot,
  EventPage,
  EventType,
  GardenSummary,
  Inspection,
  Mission,
  MissionCommand,
  ModelStatus,
  NodeStatus,
  Reading,
  Schedule,
  ScheduleUpdate,
  WateringRun,
} from "./types";

/** The backend's own address, for the MJPEG stream and WebSocket, which bypass the Next.js proxy. */
export const BACKEND_URL = (process.env.NEXT_PUBLIC_BACKEND_URL ?? "http://localhost:8000").replace(/\/$/, "");
export const VIDEO_URL = `${BACKEND_URL}/video`;
export const WS_URL = `${BACKEND_URL.replace(/^http/, "ws")}/ws`;

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      cache: "no-store",
      ...init,
      // FormData bodies (photo uploads) set their own multipart Content-Type.
      headers: typeof init?.body === "string" ? { "Content-Type": "application/json", ...init.headers } : init?.headers,
    });
  } catch {
    throw new ApiError("Can't reach the backend. Is it running?", "offline");
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const detail = typeof body?.detail === "string" ? body.detail : null;
    if (response.status === 404 && !detail) {
      throw new ApiError(`The backend doesn't provide ${path.split("?")[0]} yet.`, "missing", 404);
    }
    if (response.status >= 500 && !detail) {
      throw new ApiError("The backend hit an error. Check its terminal.", "failed", response.status);
    }
    throw new ApiError(detail ?? `Request failed (${response.status})`, "failed", response.status);
  }
  return response.status === 204 ? (undefined as T) : response.json();
}

const query = (params: Record<string, string | number | undefined>) => {
  const entries = Object.entries(params).filter(([, v]) => v !== undefined && v !== "");
  return entries.length ? `?${new URLSearchParams(entries.map(([k, v]) => [k, String(v)]))}` : "";
};

const json = (method: string, body: unknown): RequestInit => ({ method, body: JSON.stringify(body) });

export const api = {
  listBeds: (): Promise<BedSnapshot[]> =>
    isDemo() ? mockApi.listBeds() : request("/api/beds"),

  getBed: (id: number): Promise<BedSnapshot> =>
    isDemo() ? mockApi.getBed(id) : request(`/api/beds/${id}`),

  createBed: (input: BedInput): Promise<BedSnapshot> =>
    isDemo() ? mockApi.createBed(input) : request("/api/beds", json("POST", input)),

  updateBed: (id: number, patch: Partial<BedInput>): Promise<BedSnapshot> =>
    isDemo() ? mockApi.updateBed(id, patch) : request(`/api/beds/${id}`, json("PATCH", patch)),

  deleteBed: (id: number): Promise<void> =>
    isDemo() ? mockApi.deleteBed(id) : request(`/api/beds/${id}`, { method: "DELETE" }),

  getReadings: (id: number, days: number): Promise<Reading[]> =>
    isDemo() ? mockApi.getReadings(id, days) : request(`/api/beds/${id}/readings${query({ days })}`),

  getInspections: (id: number, opts: { days?: number; limit?: number } = {}): Promise<Inspection[]> =>
    isDemo()
      ? opts.days
        ? mockApi.getInspectionsSince(id, opts.days)
        : mockApi.getInspections(id, opts.limit)
      : request(`/api/beds/${id}/inspections${query(opts)}`),

  /** Runs SAM 3 on the backend: well under a second on a GPU, much longer on a CPU. */
  uploadInspection: (bedId: number, photo: Blob, name: string, takenAt?: Date): Promise<Inspection> => {
    if (isDemo()) return mockApi.uploadInspection();
    const form = new FormData();
    form.append("image", photo, name);
    if (takenAt) form.append("taken_at", takenAt.toISOString());
    return request(`/api/beds/${bedId}/inspections`, { method: "POST", body: form });
  },

  deleteInspection: (id: number): Promise<void> =>
    isDemo() ? mockApi.deleteInspection(id) : request(`/api/inspections/${id}`, { method: "DELETE" }),

  getModelStatus: (): Promise<ModelStatus> =>
    isDemo() ? mockApi.getModelStatus() : request("/api/processing/status"),

  getWateringRuns: (id: number, days = 30): Promise<WateringRun[]> =>
    isDemo() ? mockApi.getWateringRuns(id, days) : request(`/api/beds/${id}/watering${query({ days })}`),

  getMission: (): Promise<Mission | null> =>
    isDemo() ? mockApi.getMission() : request("/api/missions/current"),

  startMission: (bedIds?: number[]): Promise<Mission> =>
    isDemo() ? mockApi.startMission(bedIds) : request("/api/missions", json("POST", { bed_ids: bedIds ?? null })),

  missionCommand: (id: number, command: MissionCommand): Promise<Mission> =>
    isDemo()
      ? mockApi.missionCommand(id, command)
      : request(`/api/missions/${id}/command`, json("POST", { command })),

  water: (bedId: number, seconds: number): Promise<void> =>
    isDemo() ? mockApi.water(bedId, seconds) : request("/api/water", json("POST", { bed_id: bedId, seconds })),

  getSchedule: (): Promise<Schedule> =>
    isDemo() ? mockApi.getSchedule() : request("/api/schedule"),

  updateSchedule: (patch: ScheduleUpdate): Promise<Schedule> =>
    isDemo() ? mockApi.updateSchedule(patch) : request("/api/schedule", json("PUT", patch)),

  getEvents: (params: { type?: EventType; bed?: number; cursor?: string; limit?: number }): Promise<EventPage> =>
    isDemo() ? mockApi.getEvents(params) : request(`/api/events${query(params)}`),

  downloadEventsCsv(type?: EventType) {
    const demo = isDemo();
    const name = `aerobloom-${type ?? "all"}-events.csv`;
    const href = demo
      ? URL.createObjectURL(new Blob([mockApi.eventsCsv({ type })], { type: "text/csv" }))
      : `/api/events.csv${query({ type })}`;
    const link = Object.assign(document.createElement("a"), { href, download: name });
    link.click();
    if (demo) setTimeout(() => URL.revokeObjectURL(href), 1000);
  },

  getSummary: (): Promise<GardenSummary> =>
    isDemo() ? mockApi.getSummary() : request("/api/summary"),

  /** The Caretaker's latest reading. Uses the existing monitoring endpoint. */
  async getNode(): Promise<NodeStatus | null> {
    if (isDemo()) return mockApi.getNode();
    const { data, error } = await monitoringLatestReading({ cache: "no-store" }).catch(() => ({ data: undefined, error: true }));
    if (error || data === undefined) throw new ApiError("Can't reach the backend. Is it running?", "offline");
    if (data === null) return null;
    return {
      device_id: data.reading.device_id,
      heartbeat_at: data.received_at,
      pump: null,
      pump_bed_id: null,
      reservoir_pct: null,
      battery_v: null,
      temp_c: data.reading.air_temperature_c,
      humidity_pct: data.reading.air_humidity_percent,
      pressure_hpa: data.reading.air_pressure_hpa,
    };
  },
};
