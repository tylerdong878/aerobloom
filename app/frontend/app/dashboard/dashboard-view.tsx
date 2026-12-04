"use client";

import { DropletsIcon } from "lucide-react";
import { useEffect, useState } from "react";

import { useSession } from "@/components/session-provider";
import { Button } from "@/components/ui/button";
import { ButtonGroup } from "@/components/ui/button-group";
import { InputGroup, InputGroupAddon, InputGroupInput, InputGroupText } from "@/components/ui/input-group";
import { analysesOf } from "@/lib/analyses";
import {
  type BedSnapshot,
  droneInspectPhoto,
  gardenListBeds,
  gardenWater,
  inspectionsBedInspections,
  inspectionsDeleteInspection,
  plantsListPlantTypes,
} from "@/lib/client";
import { useDrone, useFlightControls } from "@/lib/use-drone";
import { useLatestReading } from "@/lib/use-latest-reading";

import { BedForm } from "./bed-form";
import { DroneCamera } from "./drone-camera";
import { GardenMap } from "./garden-map";
import { InspectionPhoto } from "./inspection-photo";
import { PlantPanel } from "./plant-panel";
import { ScheduleSummary } from "./schedule-summary";
import { bedStatus } from "./status";
import { messageOf, useFetch, useNow } from "./use-fetch";
import { useInspection } from "./use-inspection";
import { WeatherCard } from "./weather-card";

const PHOTOS_PER_BED = 20;
// Soil moisture and the photos change on their own as the Caretakers report and water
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

  // On wide screens the page is at least the window's height, less the header and the layout's
  // margin and padding (app/(app)/layout.tsx); the map and the photo take up the slack.
  // No card shrinks below its content, so a short window scrolls rather than clipping one.
  // The air reading is in the plant panel.
  return (
    <div className="flex flex-col gap-4 xl:min-h-[calc(100svh-var(--header-height)-4rem)]">
      {/* The map, watering, the weather and the selected bed take two thirds; the photo and the drone the other
          third. On wide screens both columns fit the window. */}
      <div className="grid gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)] lg:items-start xl:flex-1 xl:items-stretch">
        <div className="flex min-w-0 flex-col gap-4">
          <GardenMap
            fill
            beds={beds.data}
            error={beds.error}
            selectedId={selectedId}
            onSelect={setChosenId}
            onAdd={() => openBedForm(null)}
          />
          {/* Side by side only where the column is wide enough for both */}
          <div className="@container">
            <div className="grid grid-cols-1 gap-3 @md:grid-cols-2">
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
          </div>
          {watering.error && <p className="text-sm text-destructive">{watering.error}</p>}
          {/* The weather beside the bed, where the column is wide enough for both */}
          <div className="@container">
            <div className="grid grid-cols-1 gap-4 @2xl:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
              <WeatherCard />
              {selected && (
                <PlantPanel
                  bed={selected}
                  sensors={sensors}
                  onEdit={() => openBedForm(selected)}
                />
              )}
            </div>
          </div>
        </div>

        <div className="flex min-w-0 flex-col gap-4">
          {selected && (
            <InspectionPhoto
              key={selected.id}
              fill
              inspections={photos.data}
              analyses={analysesOf(plantTypes.data, selected.plant)}
              uploading={uploading && upload?.bedId === selected.id}
              error={upload?.bedId === selected.id ? upload.error : (photos.error ?? null)}
              now={now}
              onDelete={deletePhoto}
            />
          )}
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
        </div>
      </div>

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
