"use client";

import Link from "next/link";
import { Line, LineChart, ReferenceLine, ResponsiveContainer, YAxis } from "recharts";

import { Metric, Panel, StatusPill } from "@/components/common";
import { ConfirmAction } from "@/components/confirm-action";
import { Skeleton } from "@/components/ui/skeleton";
import { buttonVariants } from "@/components/ui/button";
import { api } from "@/lib/api";
import { fmtLiters, fmtStress, fmtWeekday, fmtWhen } from "@/lib/format";
import { litersFor } from "@/lib/garden";
import { useNow, useResource } from "@/lib/hooks";
import { useEventKey, useLive } from "@/lib/socket";
import { bedStatus, lightLabel, STATUS_LOOK } from "@/lib/status";
import type { BedSnapshot } from "@/lib/types";
import { cn } from "@/lib/utils";

export function SelectedBed({ bed }: { bed: BedSnapshot }) {
  const now = useNow();
  const live = useLive();
  const refresh = useEventKey((e) => e.bed_id === bed.id && e.type === "water");
  const readings = useResource(`readings:${bed.id}:7`, () => api.getReadings(bed.id, 7), refresh);
  const status = bedStatus(bed);
  const look = status ? STATUS_LOOK[status] : null;
  const watering = live.node?.pump === "running" && live.node.pump_bed_id === bed.id;
  const pumpBusy = live.node?.pump === "running";

  return (
    <Panel>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="text-xl font-bold">
            {bed.crop} <span className="text-sm font-medium text-ink-muted">Bed {bed.id}</span>
          </h2>
          <p className="mt-1 text-[13px] text-ink-muted">
            {bed.inspected_at ? `Inspected ${fmtWhen(bed.inspected_at, now)}` : "Not inspected yet"} · stress score{" "}
            {fmtStress(bed.stress)}
          </p>
        </div>
        {watering ? (
          <span className="rounded-full bg-water-soft px-3 py-1.5 text-[13px] font-semibold whitespace-nowrap text-water-text">
            Watering
          </span>
        ) : (
          <StatusPill status={status} />
        )}
      </div>

      <div className="mt-[18px]">
        <div className="flex items-baseline justify-between text-[13px] text-ink-muted">
          <span>Soil moisture, last 7 days</span>
          <span className={cn("font-mono text-[22px] font-medium", look?.text)}>
            {bed.moisture_pct === null ? "—" : `${bed.moisture_pct}%`}
          </span>
        </div>
        <div className="mt-2 h-20">
          {readings.data && !readings.data.some((r) => r.moisture_pct !== null) ? (
            <p className="flex size-full items-center justify-center rounded-lg bg-bg text-xs text-ink-muted">
              No soil sensor on this bed yet
            </p>
          ) : readings.data ? (
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={readings.data} margin={{ top: 4, right: 0, bottom: 4, left: 0 }}>
                <YAxis hide domain={[0, 80]} />
                <ReferenceLine y={bed.threshold_pct} stroke="var(--color-alert)" strokeDasharray="4 4" />
                <Line
                  type="monotone"
                  dataKey="moisture_pct"
                  stroke={look?.color ?? "var(--color-olive)"}
                  strokeWidth={2.5}
                  dot={false}
                  isAnimationActive={false}
                />
              </LineChart>
            </ResponsiveContainer>
          ) : readings.error ? (
            <p className="pt-6 text-center text-xs text-alert-text">Couldn&apos;t load the trend.</p>
          ) : (
            <Skeleton className="size-full bg-sand" />
          )}
        </div>
        <div className="mt-1 flex justify-between text-[11px] text-ink-muted">
          <span>{readings.data?.[0] ? fmtWeekday(readings.data[0].ts) : ""}</span>
          <span>Dry threshold {bed.threshold_pct}%</span>
          <span>Today</span>
        </div>
      </div>

      <div className="mt-4 grid grid-cols-3 gap-2.5 border-t border-line pt-4">
        <Metric
          label="Light"
          value={lightLabel(bed.light_lux)}
          hint={bed.light_lux !== null ? <span className="font-mono">{bed.light_lux} lux</span> : undefined}
        />
        <Metric label="Air temp" value={bed.temp_c === null ? "—" : `${Math.round(bed.temp_c)} °C`} />
        <Metric label="Humidity" value={bed.humidity_pct === null ? "—" : `${Math.round(bed.humidity_pct)}%`} />
      </div>

      <div className="mt-[18px] flex flex-wrap gap-2.5">
        <Link href={`/beds/${bed.id}`} className={cn(buttonVariants({ variant: "outline", size: "touch" }), "flex-[1_1_140px] text-sm")}>
          Open bed
        </Link>
        <ConfirmAction
          className="flex-[1_1_140px] text-sm"
          title={`Water Bed ${bed.id} now?`}
          description={`Runs the pump for ${bed.water_seconds} s, about ${fmtLiters(litersFor(bed.water_seconds))}, on the ${bed.crop.toLowerCase()} bed.`}
          confirmLabel={`Water for ${bed.water_seconds} s`}
          disabled={pumpBusy}
          onConfirm={() => api.water(bed.id, bed.water_seconds)}
        >
          {watering ? "Watering…" : pumpBusy ? "Pump busy" : "Water this bed"}
        </ConfirmAction>
      </div>
    </Panel>
  );
}
