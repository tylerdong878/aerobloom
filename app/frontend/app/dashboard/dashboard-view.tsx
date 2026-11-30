"use client";

import { DropletsIcon, ThermometerIcon } from "lucide-react";
import { useEffect, useState } from "react";

import { useSession } from "@/components/session-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ButtonGroup } from "@/components/ui/button-group";
import { Card, CardContent } from "@/components/ui/card";
import { InputGroup, InputGroupAddon, InputGroupInput, InputGroupText } from "@/components/ui/input-group";
import { analysesOf } from "@/lib/analyses";
import {
  activityListEvents,
  type BedSnapshot,
  droneInspectPhoto,
  gardenListBeds,
  gardenWater,
  type HistoryEvent,
  inspectionsBedInspections,
  inspectionsDeleteInspection,
  plantsListPlantTypes,
} from "@/lib/client";
import { useDrone, useFlightControls } from "@/lib/use-drone";
import { useLatestReading } from "@/lib/use-latest-reading";
import { cn } from "@/lib/utils";

import { BedForm } from "./bed-form";
import { DroneCamera } from "./drone-camera";
import { GardenMap } from "./garden-map";
import { InspectionPhoto } from "./inspection-photo";
import { PlantPanel } from "./plant-panel";
import { ScheduleSummary } from "./schedule-summary";
import { airReadingValid, bedStatus, clock, eventDot, sensorStatus } from "./status";
import { messageOf, useFetch, useNow } from "./use-fetch";
import { useInspection } from "./use-inspection";

const RECENT_EVENTS = 4;
const PHOTOS_PER_BED = 20;
// Soil moisture and the history change on their own as the Caretakers report and water
const POLL_MS = 5000;
// After a flight, the drone uploads its photos; keep looking for them this long
const PHOTO_UPLOAD_WINDOW_MS = 90_000;

export function DashboardView() {
  // Bumped after any change, so everything that could have changed reloads.
  const [version, setVersion] = useState(0);
  const refresh = () => setVersion((current) => current + 1);

  const [tick, setTick] = useState(0);
  useEffect(() => {
    const timer = setInterval(() => setTick((current) => current + 1), POLL_MS);
    return () => clearInterval(timer);
  }, []);

  const { garden } = useSession();
  const gardenId = garden.id;
  const beds = useFetch(() => gardenListBeds({ path: { garden_id: gardenId } }), [gardenId, version, tick]);
  const events = useFetch(
    () => activityListEvents({ path: { garden_id: gardenId }, query: { limit: RECENT_EVENTS } }),
    [gardenId, version, tick],
  );
  const sensors = useLatestReading(gardenId);
  const plantTypes = useFetch(() => plantsListPlantTypes(), []);
  const drone = useDrone(gardenId);
  const flight = useFlightControls(gardenId);
  const now = useNow();

  // When a flight ends, reload, then keep checking for its photos while they upload
  const flying = drone?.mission?.active ?? false;
  const [wasFlying, setWasFlying] = useState(false);
  const [watchingPhotos, setWatchingPhotos] = useState(false);
  if (flying !== wasFlying) {
    setWasFlying(flying);
    if (!flying) {
      setWatchingPhotos(true);
      refresh();
    }
  }
  useEffect(() => {
    if (!watchingPhotos) return;
    const timer = setTimeout(() => setWatchingPhotos(false), PHOTO_UPLOAD_WINDOW_MS);
    return () => clearTimeout(timer);
  }, [watchingPhotos]);

  const [chosenId, setChosenId] = useState<number | null>(null);
  const list = beds.data ?? [];
  const selected =
    list.find((bed) => bed.id === chosenId) ??
    list.find((bed) => bedStatus(bed) === "needs_water") ??
    list[0] ??
    null;
  const selectedId = selected?.id ?? null;

  const photos = useFetch(
    () =>
      selectedId === null
        ? Promise.resolve({ data: [] })
        : inspectionsBedInspections({ path: { bed_id: selectedId }, query: { limit: PHOTOS_PER_BED } }),
    [selectedId, version, watchingPhotos ? tick : 0],
  );

  // Watering the selected bed by hand, for its own pump time unless someone types another
  const [watering, setWatering] = useState<{ busy: boolean; error: string | null }>({ busy: false, error: null });
  const [typed, setTyped] = useState<{ bedId: number; text: string } | null>(null);
  const secondsText = selected && typed?.bedId === selected.id ? typed.text : String(selected?.water_seconds ?? "");
  const seconds = Number(secondsText);
  // The backend takes 1 to 120 s
  const secondsValid = secondsText !== "" && Number.isInteger(seconds) && seconds >= 1 && seconds <= 120;
  async function water(bed: BedSnapshot, seconds: number) {
    setWatering({ busy: true, error: null });
    try {
      await gardenWater({ body: { bed_id: bed.id, seconds } });
      setWatering({ busy: false, error: null });
      // The next watering starts from the bed's own pump time again
      setTyped(null);
      refresh();
    } catch (error) {
      setWatering({ busy: false, error: messageOf(error) });
    }
  }

  // A photo of the selected bed from the drone camera, through SAM 3.
  const inspection = useInspection(refresh);
  const { upload, busy: uploading } = inspection;

  async function deletePhoto(id: number) {
    await inspectionsDeleteInspection({ path: { inspection_id: id } });
    refresh();
  }

  // The sheets remount with a new key each time they open, so their forms start fresh.
  const [bedForm, setBedForm] = useState<{ open: boolean; bed: BedSnapshot | null; key: number }>({
    open: false,
    bed: null,
    key: 0,
  });
  const openBedForm = (bed: BedSnapshot | null) =>
    setBedForm((current) => ({ open: true, bed, key: current.key + 1 }));

  const reading = sensors.latest?.reading;
  const air = reading && airReadingValid(reading) ? reading : undefined;
  const airStatus = sensorStatus(sensors);
  const droneWhere = !drone?.connected
    ? null
    : flying && drone.mission
      ? `Out inspecting Bed ${drone.mission.bed_id}`
      : (drone.telemetry?.height_cm ?? 0) > 0
        ? "Drone flying"
        : "Drone on the pad";

  return (
    <div className="flex flex-col gap-4">
      {/* The garden's hardware at a glance */}
      <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-sm">
        <span
          className="flex items-center gap-1.5 text-muted-foreground"
          title={`Caretaker air sensor: ${airStatus.label}`}
        >
          <span className={cn("size-2 rounded-full", airStatus.dot)} />
          <ThermometerIcon className="size-4" />
          <span className="text-foreground tabular-nums">
            {air
              ? `${air.air_temperature_c.toFixed(1)} °C · ${air.air_humidity_percent.toFixed(0)}%`
              : reading
                ? "Check air sensor"
                : "–"}
          </span>
        </span>
        <span
          className="flex items-center gap-1.5 text-muted-foreground"
          title={drone?.connected ? "Drone camera streaming" : "The drone bridge isn't streaming"}
        >
          <span className={cn("size-2 rounded-full", drone?.connected ? "bg-emerald-500" : "bg-muted-foreground/40")} />
          {drone?.connected ? (
            <>
              Drone
              {drone.telemetry && (
                <span className="text-foreground tabular-nums">{drone.telemetry.battery_pct}%</span>
              )}
            </>
          ) : (
            "Drone not connected"
          )}
        </span>
        {drone?.sim && <Badge variant="secondary">Simulation</Badge>}
      </div>

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]">
        <div className="flex min-w-0 flex-col gap-4">
          <GardenMap
            beds={beds.data}
            error={beds.error}
            selectedId={selectedId}
            onSelect={setChosenId}
            onAdd={() => openBedForm(null)}
            drone={droneWhere}
          />
          <div className="grid gap-3 sm:grid-cols-2">
            <ButtonGroup className="w-full">
              <InputGroup className="h-11 w-20 shrink-0">
                <InputGroupInput
                  type="number"
                  inputMode="numeric"
                  min={1}
                  max={120}
                  step={1}
                  value={secondsText}
                  disabled={!selected?.pump_ready}
                  aria-invalid={selected ? !secondsValid : undefined}
                  aria-label={selected ? `Seconds to water Bed ${selected.id}` : "Seconds to water"}
                  title="1 to 120 s"
                  onChange={(event) => selected && setTyped({ bedId: selected.id, text: event.target.value })}
                  className="tabular-nums"
                />
                <InputGroupAddon align="inline-end">
                  <InputGroupText>s</InputGroupText>
                </InputGroupAddon>
              </InputGroup>
              <Button
                size="lg"
                variant="outline"
                className="h-11 flex-1"
                disabled={!selected?.pump_ready || watering.busy || !secondsValid}
                title={selected?.pump_ready ? undefined : "This bed's Caretaker has no pump connected, or isn't reporting"}
                onClick={() => selected && void water(selected, seconds)}
              >
                <DropletsIcon />
                {selected?.pump_ready ? `Water Bed ${selected.id}` : "Pump not connected"}
              </Button>
            </ButtonGroup>
            <ScheduleSummary />
          </div>
          {watering.error && <p className="text-sm text-destructive">{watering.error}</p>}
        </div>

        <div className="flex min-w-0 flex-col gap-4">
          {drone?.connected && (
            <DroneCamera
              drone={drone}
              bedId={selectedId}
              busy={uploading}
              onPhoto={() =>
                selectedId !== null &&
                void inspection.inspect(selectedId, (bedId) => droneInspectPhoto({ body: { bed_id: bedId } }))
              }
              onFly={() => selectedId !== null && void flight.fly(selectedId)}
              onStop={() => void flight.stop()}
              flightError={flight.error}
            />
          )}
          {selected && (
            <PlantPanel
              bed={selected}
              sensors={sensors}
              now={now}
              onEdit={() => openBedForm(selected)}
            />
          )}
          {selected && (
            <InspectionPhoto
              key={selected.id}
              inspections={photos.data}
              analyses={analysesOf(plantTypes.data, selected.plant)}
              uploading={uploading && upload?.bedId === selected.id}
              error={upload?.bedId === selected.id ? upload.error : (photos.error ?? null)}
              now={now}
              onDelete={deletePhoto}
            />
          )}
        </div>
      </div>

      <Card size="sm">
        <CardContent className="flex flex-col gap-2 sm:flex-row sm:items-center sm:gap-6">
          <span className="shrink-0 text-muted-foreground">Recent</span>
          {events.data?.items.length === 0 && (
            <span className="text-muted-foreground">Nothing yet. Inspection photos show up here.</span>
          )}
          {events.error && !events.data && <span className="text-muted-foreground">{events.error}</span>}
          <ul className="flex min-w-0 flex-col gap-2 sm:flex-row sm:gap-6 sm:overflow-x-auto">
            {events.data?.items.map((event) => (
              <li key={event.id} className="flex shrink-0 items-center gap-2" title={event.detail}>
                <span className={cn("size-2 rounded-full", eventDot(event))} />
                {describe(event)}
                <span className="text-xs text-muted-foreground tabular-nums">{when(event.ts, now)}</span>
              </li>
            ))}
          </ul>
        </CardContent>
      </Card>

      {bedForm.key > 0 && (
        <BedForm
          key={bedForm.key}
          open={bedForm.open}
          onOpenChange={(open) => setBedForm((current) => ({ ...current, open }))}
          bed={bedForm.bed}
          onSaved={(bed) => {
            setChosenId(bed.id);
            refresh();
          }}
          onDeleted={() => {
            setChosenId(null);
            refresh();
          }}
        />
      )}
    </div>
  );
}

function describe(event: HistoryEvent) {
  const bed = event.bed_id !== null ? `Bed ${event.bed_id}` : "Garden";
  if (event.type === "inspect") return `${bed} inspected`;
  // "Scheduled flight 07:30 · Skipped: no bed needs a look", "Inspection flight · Done"
  if (event.type === "flight") return `${bed}: ${event.detail} · ${event.result}`;
  return `${bed}: ${event.detail}`;
}

/** Time for today's events, the date for older ones. */
function when(iso: string, now: number) {
  const date = new Date(iso);
  if (now > 0 && new Date(now).toDateString() === date.toDateString()) return clock(iso);
  return date.toLocaleDateString([], { month: "short", day: "numeric" });
}
