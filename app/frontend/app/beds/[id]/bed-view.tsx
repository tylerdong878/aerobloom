"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Async, ErrorState, LoadingBlock, PageBody, PageHeader, Panel, Segmented, StatCard, StatGrid, StatusPill } from "@/components/common";
import { AutoWaterForm, WateringTable } from "@/components/bed/bed-parts";
import { PhotoGrid } from "@/components/bed/inspections";
import { BedForm } from "@/components/bed/bed-form";
import { ChartLegend, MoistureChart } from "@/components/bed/moisture-chart";
import { ConfirmAction } from "@/components/confirm-action";
import { buttonVariants } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import { fmtDate, fmtLiters, fmtStress, fmtWhen } from "@/lib/format";
import { litersFor } from "@/lib/garden";
import { useNow, useResource } from "@/lib/hooks";
import { isMissionActive, useEventKey, useLive } from "@/lib/socket";
import { bedStatus, lightLabel, STATUS_LOOK } from "@/lib/status";
import type { BedSettings, BedSnapshot, Reading } from "@/lib/types";

export function BedView({ id }: { id: number }) {
  const bedKey = useEventKey((e) => e.bed_id === id);
  const bed = useResource(`bed:${id}`, () => api.getBed(id), bedKey);

  return (
    <PageBody>
      <p className="text-sm text-ink-muted">
        <Link href={`/?bed=${id}`}>Garden</Link> / Bed {id}
      </p>
      <Async
        res={bed}
        loading={
          <>
            <LoadingBlock rows={2} className="max-w-md" />
            <StatGrid min={200}>
              {Array.from({ length: 4 }, (_, i) => (
                <Skeleton key={i} className="h-[110px] rounded-card bg-sand" />
              ))}
            </StatGrid>
          </>
        }
      >
        {(data) => <BedDetail bed={data} refreshKey={bedKey} onSaved={bed.reload} />}
      </Async>
    </PageBody>
  );
}

function BedDetail({ bed, refreshKey, onSaved }: { bed: BedSnapshot; refreshKey: number; onSaved: () => void }) {
  const now = useNow();
  const live = useLive();
  const router = useRouter();
  const [days, setDays] = useState<7 | 30>(7);
  const [edits, setEdits] = useState<Partial<BedSettings>>({});
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);

  const readings = useResource(`readings:${bed.id}:${days}`, () => api.getReadings(bed.id, days), refreshKey);
  const week = useResource(`readings:${bed.id}:7`, () => api.getReadings(bed.id, 7), refreshKey);
  const stressPoints = useResource(`inspections:${bed.id}:${days}`, () => api.getInspections(bed.id, { days }), refreshKey);
  const runs = useResource(`runs:${bed.id}`, () => api.getWateringRuns(bed.id, 30), refreshKey);
  const photos = useResource(`photos:${bed.id}`, () => api.getInspections(bed.id, { limit: 8 }), refreshKey);
  const schedule = useResource("schedule", api.getSchedule);

  const draft: BedSettings = {
    threshold_pct: edits.threshold_pct ?? bed.threshold_pct,
    water_seconds: edits.water_seconds ?? bed.water_seconds,
    auto_water: edits.auto_water ?? bed.auto_water,
  };
  const dirty =
    draft.threshold_pct !== bed.threshold_pct ||
    draft.water_seconds !== bed.water_seconds ||
    draft.auto_water !== bed.auto_water;

  const status = bedStatus(bed);
  const look = status ? STATUS_LOOK[status] : null;
  const watering = live.node?.pump === "running" && live.node.pump_bed_id === bed.id;
  const pumpBusy = live.node?.pump === "running";
  const change = weekChange(week.data);

  async function save() {
    setSaving(true);
    setSaveError(null);
    try {
      await api.updateBed(bed.id, draft);
      setEdits({});
      setSaved(true);
      onSaved();
    } catch (e) {
      setSaveError(e instanceof Error ? e.message : String(e));
    } finally {
      setSaving(false);
    }
  }

  return (
    <>
      <PageHeader
        title={`${bed.crop} · Bed ${bed.id}`}
        badge={
          watering ? (
            <span className="rounded-full bg-water-soft px-3 py-1.5 text-[13px] font-semibold text-water-text">Watering</span>
          ) : (
            <StatusPill status={status} />
          )
        }
        subtitle={`${bed.planted_on ? `Planted ${fmtDate(`${bed.planted_on}T12:00:00`)} · ` : ""}${bed.plant_count} plant${bed.plant_count === 1 ? "" : "s"} · ${
          bed.inspected_at ? `last inspected ${fmtWhen(bed.inspected_at, now)}` : "not inspected yet"
        }`}
        actions={
          <>
            <BedForm bed={bed} onSaved={onSaved} onDeleted={() => router.push("/beds")} />
            {isMissionActive(live.mission) ? (
              <Link href="/mission" className={buttonVariants({ variant: "outline", size: "touch" })}>
                View live mission
              </Link>
            ) : (
              <ConfirmAction
                variant="outline"
                confirmVariant="default"
                title={`Inspect Bed ${bed.id}?`}
                description="The drone takes off, photographs just this bed, and returns to the home pad."
                confirmLabel="Start inspection"
                pendingLabel="Starting…"
                onConfirm={async () => {
                  await api.startMission([bed.id]);
                  router.push("/mission");
                }}
              >
                Inspect this bed
              </ConfirmAction>
            )}
            <ConfirmAction
              title={`Water Bed ${bed.id} for ${draft.water_seconds} s?`}
              description={`About ${fmtLiters(litersFor(draft.water_seconds))} of water. The pump stops early if the reservoir runs low.`}
              confirmLabel="Water now"
              disabled={pumpBusy}
              onConfirm={() => api.water(bed.id, draft.water_seconds)}
            >
              {watering ? "Watering…" : pumpBusy ? "Pump busy" : `Water for ${draft.water_seconds} s`}
            </ConfirmAction>
          </>
        }
      />

      <StatGrid min={200}>
        <StatCard
          label="Soil moisture"
          value={bed.moisture_pct === null ? "—" : `${bed.moisture_pct}%`}
          valueClassName={look?.text}
          hint={
            bed.moisture_pct === null
              ? "No soil sensor yet"
              : change === null
                ? "No trend yet"
                : change === 0
                  ? "Steady this week"
                  : `${change > 0 ? "Up" : "Down"} ${Math.abs(change)} pts this week`
          }
        />
        <StatCard
          label="Plant stress"
          value={fmtStress(bed.stress)}
          hint={bed.stress === null ? "After the first inspection" : "0 is healthy, 1 is severe"}
        />
        <StatCard
          label="Light"
          value={lightLabel(bed.light_lux)}
          hint={bed.light_lux === null ? undefined : `${bed.light_lux} lux now`}
        />
        <StatCard
          label="Air"
          value={bed.temp_c === null ? "—" : `${Math.round(bed.temp_c)} °C`}
          hint={bed.humidity_pct === null ? undefined : `Humidity ${Math.round(bed.humidity_pct)}%`}
        />
      </StatGrid>

      <div className="flex flex-wrap gap-5">
        <Panel
          title="Soil moisture and stress"
          className="flex-[999_1_640px]"
          headerClassName="mb-0"
          action={
            <Segmented
              label="Time range"
              value={days}
              onChange={setDays}
              options={[
                { value: 7, label: "7 days" },
                { value: 30, label: "30 days" },
              ]}
            />
          }
        >
          <ChartLegend />
          {readings.data && stressPoints.data ? (
            <MoistureChart
              readings={readings.data}
              inspections={stressPoints.data}
              runs={runs.data ?? []}
              threshold={draft.threshold_pct}
              days={days}
            />
          ) : readings.error || stressPoints.error ? (
            <ErrorState message={readings.error ?? stressPoints.error ?? ""} onRetry={() => { readings.reload(); stressPoints.reload(); }} />
          ) : (
            <Skeleton className="h-[260px] rounded-xl bg-sand" />
          )}
        </Panel>

        <AutoWaterForm
          draft={draft}
          onChange={(patch) => {
            setEdits((prev) => ({ ...prev, ...patch }));
            setSaved(false);
          }}
          dirty={dirty}
          saving={saving}
          saved={saved}
          error={saveError}
          onSave={save}
          onReset={() => setEdits({})}
          maxRuns={schedule.data?.rules.max_runs_per_day ?? null}
        />
      </div>

      <PhotoGrid
        bed={bed}
        res={photos}
        now={now}
        onChanged={() => {
          onSaved();
          photos.reload();
          stressPoints.reload();
        }}
      />
      <WateringTable res={runs} />
    </>
  );
}

function weekChange(readings?: Reading[]) {
  const values = readings?.flatMap((r) => (r.moisture_pct === null ? [] : [r.moisture_pct])) ?? [];
  if (values.length < 2) return null;
  return Math.round(values[values.length - 1] - values[0]);
}
