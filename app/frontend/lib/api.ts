// Every REST call the dashboard makes goes through here. Calls go to /api/..., which
// next.config.ts proxies to FastAPI.

import { ApiError } from "./errors";
import type {
  BedInput,
  BedSnapshot,
  DroneMission,
  DroneStatus,
  EventPage,
  EventType,
  Inspection,
  Schedule,
  ScheduleUpdate,
  Season,
  SimView,
  SimWeather,
} from "./types";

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
  listBeds: (): Promise<BedSnapshot[]> => request("/api/beds"),

  createBed: (input: BedInput): Promise<BedSnapshot> => request("/api/beds", json("POST", input)),

  updateBed: (id: number, patch: Partial<BedInput>): Promise<BedSnapshot> =>
    request(`/api/beds/${id}`, json("PATCH", patch)),

  deleteBed: (id: number): Promise<void> => request(`/api/beds/${id}`, { method: "DELETE" }),

  /** With days: everything in that window, oldest first. Otherwise the latest few, newest first. */
  getInspections: (id: number, opts: { days?: number; limit?: number } = {}): Promise<Inspection[]> =>
    request(`/api/beds/${id}/inspections${query(opts)}`),

  /** Runs SAM 3 on the backend: well under a second on a GPU, much longer on a CPU. */
  uploadInspection: (bedId: number, photo: Blob, name: string): Promise<Inspection> => {
    const form = new FormData();
    form.append("image", photo, name);
    return request(`/api/beds/${bedId}/inspections`, { method: "POST", body: form });
  },

  getDrone: (): Promise<DroneStatus> => request("/api/drone/status"),

  /** Inspects a bed from the drone camera's current frame, through SAM 3 like an upload. */
  droneInspection: (bedId: number): Promise<Inspection> =>
    request("/api/drone/photo", json("POST", { bed_id: bedId })),

  /** Sends the drone to the bed's plants. Returns at once; follow `mission` in getDrone. */
  startInspectionFlight: (bedId: number): Promise<DroneMission> =>
    request("/api/drone/inspect", json("POST", { bed_id: bedId })),

  /** Stops the inspection flight; the drone hovers where it is. */
  cancelInspectionFlight: (): Promise<DroneMission> => request("/api/drone/cancel", { method: "POST" }),

  deleteInspection: (id: number): Promise<void> => request(`/api/inspections/${id}`, { method: "DELETE" }),

  /** Runs the bed's pump; its Caretaker starts within a few seconds. */
  water: (bedId: number, seconds: number): Promise<unknown> =>
    request("/api/water", json("POST", { bed_id: bedId, seconds })),

  getSim: (): Promise<SimView> => request("/api/sim"),

  updateSim: (patch: {
    speed?: number;
    weather?: SimWeather;
    temp_offset_c?: number;
    jump_to?: Season;
  }): Promise<SimView> => request("/api/sim/controls", json("PUT", patch)),

  getSchedule: (): Promise<Schedule> => request("/api/schedule"),

  updateSchedule: (patch: ScheduleUpdate): Promise<Schedule> => request("/api/schedule", json("PUT", patch)),

  getEvents: (params: { type?: EventType; bed?: number; limit?: number }): Promise<EventPage> =>
    request(`/api/events${query(params)}`),
};
