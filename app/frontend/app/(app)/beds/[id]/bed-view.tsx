"use client";

import { PencilIcon, SproutIcon } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { BedForm } from "@/app/dashboard/bed-form";
import { InspectionPhoto } from "@/app/dashboard/inspection-photo";
import { bedStatus, statusLook, statusReason } from "@/app/dashboard/status";
import { useFetch, useNow } from "@/app/dashboard/use-fetch";
import { useSession } from "@/components/session-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardFooter } from "@/components/ui/card";
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "@/components/ui/empty";
import { Skeleton } from "@/components/ui/skeleton";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { analysesOf } from "@/lib/analyses";
import type { AnalysisInfo } from "@/lib/client";
import {
  gardenBedReadings,
  gardenBedWatering,
  gardenGetBed,
  gardenListBeds,
  inspectionsBedInspections,
  inspectionsDeleteInspection,
  plantsListPlantTypes,
} from "@/lib/client";
import { usePageCrumb } from "@/lib/page-crumb";
import { cn } from "@/lib/utils";

import { saveLastBed } from "../last-bed";
import { AnalysisCards } from "./analysis-cards";
import { BedTabs } from "./bed-tabs";
import { MoistureChart } from "./moisture-chart";
import { Filmstrip } from "./filmstrip";
import { BED_RANGES, type BedRange, bedRange, dayAxis } from "./time";

/**
 * One bed over time: its photos with plant outlines, plant count, moisture against
 * waterings, and whatever its plant type's analyses measure in the photos.
 */
export function BedView({ bedId, initialRange }: { bedId: number; initialRange: BedRange }) {
  const router = useRouter();
  const { garden, gardens, chooseGarden } = useSession();
  const now = useNow();
  const [range, setRangeState] = useState(initialRange);
  function setRange(next: BedRange) {
    setRangeState(next);
    // In the URL too, without a navigation, so switching beds and shared links keep it
    window.history.replaceState(null, "", `?range=${next}`);
  }
  const { hours } = bedRange(range);
  // Photos and waterings come by the day, then get trimmed to the range as they load (not
  // as the clock moves, so a photo doesn't drop out while it's being looked at); the soil
  // comes in finer stretches over an hour or a day
  const days = Math.ceil(hours / 24);
  const inRange = async <T extends { ts: string }>(load: Promise<{ data: T[] }>) => {
    const since = Date.now() - hours * 3_600_000;
    const { data } = await load;
    return { data: data.filter((row) => Date.parse(row.ts) >= since) };
  };

  // Bumped after any change, so everything that could have changed reloads.
  const [version, setVersion] = useState(0);
  const refresh = () => setVersion((current) => current + 1);
  const bed = useFetch(() => gardenGetBed({ path: { bed_id: bedId } }), [bedId, version]);
  const beds = useFetch(() => gardenListBeds({ path: { garden_id: garden.id } }), [garden.id, version]);
  const photos = useFetch(
    () => inRange(inspectionsBedInspections({ path: { bed_id: bedId }, query: { days } })),
    [bedId, hours, version],
  );
  // The bed's latest photos, for the big photo when an hour or a day has none of its own
  const latest = useFetch(
    () =>
      hours <= 24
        ? inspectionsBedInspections({ path: { bed_id: bedId }, query: { limit: 8 } })
        : Promise.resolve({ data: [] }),
    [bedId, hours <= 24, version],
  );
  // The soil and waterings also reload with the page's clock, every minute, so the chart
  // keeps up with the Caretaker and its right edge moves with the newest point
  const readings = useFetch(
    () => gardenBedReadings({ path: { bed_id: bedId }, query: hours <= 24 ? { hours } : { days } }),
    [bedId, hours, now],
  );
  const waterings = useFetch(
    () => inRange(gardenBedWatering({ path: { bed_id: bedId }, query: { days } })),
    [bedId, hours, now],
  );
  const plantTypes = useFetch(() => plantsListPlantTypes(), []);
  // Which bed, in the site header too, so it's there after scrolling down
  usePageCrumb(bed.data ? `Bed ${bed.data.id} · ${bed.data.plant_name}` : null);

  // So Beds opens on this one next time
  const bedGarden = bed.data?.garden_id;
  useEffect(() => {
    if (bedGarden === garden.id) saveLastBed(bedGarden, bedId);
  }, [bedGarden, garden.id, bedId]);

  const [selectedId, setSelectedId] = useState<number | null>(null);
  const oldestFirst = photos.data ?? [];
  // The big photo: the range's photos, or with none in the range, the bed's latest
  const newestFirst = oldestFirst.length > 0 ? [...oldestFirst].reverse() : (latest.data ?? []);
  const shownIndex = Math.max(0, newestFirst.findIndex((photo) => photo.id === selectedId));
  const shownId = newestFirst[shownIndex]?.id ?? null;

  // The sheet remounts with a new key each time it opens, so its form starts fresh.
  const [form, setForm] = useState<{ open: boolean; key: number; adding: boolean }>({
    open: false,
    key: 0,
    adding: false,
  });
  const openForm = (adding: boolean) => setForm((state) => ({ open: true, key: state.key + 1, adding }));

  if (bed.data === undefined) {
    return bed.error ? (
      <Empty className="border">
        <EmptyHeader>
          <EmptyMedia variant="icon">
            <SproutIcon />
          </EmptyMedia>
          <EmptyTitle>Can&rsquo;t show this bed</EmptyTitle>
          <EmptyDescription>{bed.error}</EmptyDescription>
        </EmptyHeader>
        <EmptyContent>
          <Button variant="outline" render={<Link href="/beds" />} nativeButton={false}>
            Open another bed
          </Button>
        </EmptyContent>
      </Empty>
    ) : (
      <Skeleton className="h-96 rounded-xl" />
    );
  }

  // A link to a bed in another of your gardens: offer to switch. (Switching gardens while
  // on a bed goes back to Beds; see GardenScope.)
  if (bed.data.garden_id !== garden.id) {
    const owner = gardens.find((option) => option.id === bed.data!.garden_id);
    return (
      <Empty className="border">
        <EmptyHeader>
          <EmptyMedia variant="icon">
            <SproutIcon />
          </EmptyMedia>
          <EmptyTitle>This bed is in {owner?.name ?? "another garden"}</EmptyTitle>
          <EmptyDescription>You&rsquo;re looking at {garden.name}.</EmptyDescription>
        </EmptyHeader>
        <EmptyContent>
          {owner && (
            <Button
              onClick={() => {
                // Beds opens on it once the garden switches
                saveLastBed(owner.id, bedId);
                chooseGarden(owner.id);
              }}
            >
              Switch to {owner.name}
            </Button>
          )}
        </EmptyContent>
      </Empty>
    );
  }

  const current = bed.data;
  const analyses = analysesOf(plantTypes.data, current.plant);
  // Shares of the plant go beside the photo they're read from, the fruit (such as
  // ripeness) above the leaves' colours; trends below it, after the soil
  const besidePhoto = (analysis: AnalysisInfo) => analysis.display !== "trend";
  const beside = analyses
    .filter(besidePhoto)
    .toSorted((a, b) => Number(a.display !== "breakdown") - Number(b.display !== "breakdown"));
  const below = analyses.filter((analysis) => !besidePhoto(analysis));
  const look = statusLook(bedStatus(current));
  const reason = statusReason(current);
  const planted = current.planted_on ? Date.parse(`${current.planted_on}T00:00`) : null;
  const plantedDaysAgo = planted !== null && now > 0 ? Math.floor((now - planted) / 86_400_000) : null;
  // In a gardener's terms: the drone's waypoint and marker are in Edit, where they're set
  const details = [
    `${current.plant_count} ${current.plant_count === 1 ? "plant" : "plants"}`,
    planted !== null &&
      `planted ${new Date(planted).toLocaleDateString([], { month: "short", day: "numeric", year: "numeric" })}` +
        (plantedDaysAgo !== null && plantedDaysAgo >= 0
          ? ` (${plantedDaysAgo === 1 ? "1 day" : `${plantedDaysAgo} days`} ago)`
          : ""),
    current.auto_water
      ? `waters ${current.water_seconds} s when the soil drops below ${current.threshold_pct}%`
      : "automatic watering off",
  ].filter(Boolean);
  const thumbnail = newestFirst[0]?.image_url;
  const axis = now > 0 ? dayAxis(range, now, garden.timezone) : null;
  // Just after switching beds, the last one shows until the new one loads; its buttons wait.
  const switching = current.id !== bedId;

  return (
    <div className="flex flex-col gap-4">
      <BedTabs current={current.id} beds={beds.data ?? [current]} range={range} onAdd={() => openForm(true)} />

      <Card size="sm" className="gap-0 py-0">
        <div className="flex items-center gap-3 p-(--card-spacing)">
          <span className="flex size-12 shrink-0 items-center justify-center overflow-hidden rounded-lg bg-muted text-muted-foreground">
            {thumbnail ? (
              // eslint-disable-next-line @next/next/no-img-element -- a signed Supabase URL
              <img src={thumbnail} alt="" className="size-full object-cover" />
            ) : (
              <SproutIcon className="size-5" />
            )}
          </span>
          <div className="flex min-w-0 flex-1 flex-col gap-1">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-xl font-semibold">{current.plant_name}</h2>
              <Badge variant="secondary" className="font-mono tracking-wide uppercase">
                Bed {current.id}
              </Badge>
              <Badge variant="outline" className="gap-1.5">
                <span className={cn("size-2 rounded-full", look.dot)} />
                {look.label}
                {reason && <span className="font-normal text-muted-foreground">· {reason}</span>}
              </Badge>
            </div>
            <p className="text-sm text-muted-foreground">{details.join(" · ")}</p>
          </div>
          <Button variant="outline" className="shrink-0" disabled={switching} onClick={() => openForm(false)}>
            <PencilIcon />
            <span className="max-sm:sr-only">Edit</span>
          </Button>
        </div>
        {/* The range everything below shows */}
        <CardFooter className="gap-3">
          <span className="text-sm text-muted-foreground">Showing</span>
          <ToggleGroup
            variant="outline"
            size="sm"
            value={[range]}
            onValueChange={(value: string[]) => value[0] && setRange(value[0] as BedRange)}
            aria-label="Time range"
            // On a phone the six ranges are wider than the screen: they scroll, not the page
            className="min-w-0 overflow-x-auto"
          >
            {BED_RANGES.map((option) => (
              <ToggleGroupItem key={option.value} value={option.value} className="bg-background px-3">
                {option.label}
              </ToggleGroupItem>
            ))}
          </ToggleGroup>
        </CardFooter>
      </Card>

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
        <InspectionPhoto
          inspections={
            photos.data === undefined || (oldestFirst.length === 0 && latest.data === undefined)
              ? undefined
              : newestFirst
          }
          index={shownIndex}
          onIndexChange={(index) => setSelectedId(newestFirst[index]?.id ?? null)}
          analyses={analyses}
          uploading={false}
          error={photos.error}
          now={now}
          onDelete={async (id) => {
            await inspectionsDeleteInspection({ path: { inspection_id: id } });
            setSelectedId(null);
            refresh();
          }}
          // The ripeness card beside the photo already says what its colours mean
          showLegend={false}
          stretch
          below={
            <Filmstrip photos={oldestFirst} selectedId={shownId} onSelect={setSelectedId} timeZone={garden.timezone} />
          }
        />
        <div className="flex min-w-0 flex-col gap-4">
          {axis ? (
            <>
              {beside.map((analysis) => (
                <AnalysisCards
                  key={analysis.key}
                  analysis={analysis}
                  photos={oldestFirst}
                  axis={axis}
                  selectedId={shownId}
                  onSelect={setSelectedId}
                />
              ))}
            </>
          ) : (
            <Skeleton className="h-96 rounded-xl" />
          )}
        </div>
      </div>

      {axis && (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          <MoistureChart
            readings={readings.data ?? []}
            waterings={waterings.data ?? []}
            threshold={current.threshold_pct}
            axis={axis}
          />
          {below.map((analysis) => (
            <AnalysisCards
              key={analysis.key}
              analysis={analysis}
              photos={oldestFirst}
              axis={axis}
              selectedId={shownId}
              onSelect={setSelectedId}
            />
          ))}
        </div>
      )}

      {form.key > 0 && (
        <BedForm
          key={form.key}
          open={form.open}
          onOpenChange={(open) => setForm((state) => ({ ...state, open }))}
          bed={form.adding ? null : current}
          onSaved={(saved) => (form.adding ? router.push(`/beds/${saved.id}`) : refresh())}
          onDeleted={() => router.replace("/beds")}
        />
      )}
    </div>
  );
}
