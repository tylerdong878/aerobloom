"use client";

import {
  ComposedChart,
  Line,
  ReferenceArea,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { fmtDate, fmtDayTime, fmtWeekday } from "@/lib/format";
import type { Inspection, Reading, WateringRun } from "@/lib/types";

const HOUR = 3_600_000;

export function MoistureChart({
  readings,
  inspections,
  runs,
  threshold,
  days,
}: {
  readings: Reading[];
  inspections: Inspection[];
  runs: WateringRun[];
  threshold: number;
  days: number;
}) {
  const hasMoisture = readings.some((r) => r.moisture_pct !== null);
  // The axis ends at the newest data point, which may be an inspection when no sensor reports.
  const times = [...readings, ...inspections].map((r) => Date.parse(r.ts));
  if (times.length === 0 || (!hasMoisture && inspections.length === 0)) {
    return (
      <p className="flex h-[260px] items-center justify-center rounded-xl bg-bg px-6 text-center text-sm text-ink-muted">
        No moisture or stress data yet. Moisture appears once a soil sensor is wired to this bed, and
        stress after the first inspection photo.
      </p>
    );
  }
  const end = Math.max(...times);
  const start = end - days * 24 * HOUR;
  const moisture = readings.map((r) => ({ t: Date.parse(r.ts), moisture: r.moisture_pct }));
  const stress = inspections.map((i) => ({ t: Date.parse(i.ts), stress: i.stress }));
  const half = (days > 7 ? 5 : 1.5) * HOUR;
  const peak = Math.max(60, ...moisture.map((m) => m.moisture ?? 0));
  const tickCount = days > 7 ? 6 : 7;
  const ticks = Array.from({ length: tickCount }, (_, i) => start + ((i + 1) * (end - start)) / tickCount);

  return (
    <ResponsiveContainer width="100%" height={260}>
      <ComposedChart margin={{ top: 8, right: 4, bottom: 0, left: -12 }}>
        <XAxis
          type="number"
          dataKey="t"
          domain={[start, end]}
          ticks={ticks}
          tickFormatter={(t: number) => (days > 7 ? fmtDate(t) : fmtWeekday(t))}
          tick={{ fontSize: 12, fill: "var(--color-ink-muted)" }}
          tickLine={false}
          axisLine={{ stroke: "var(--color-line)" }}
          allowDuplicatedCategory={false}
        />
        <YAxis
          yAxisId="m"
          domain={[0, Math.ceil(peak / 10) * 10]}
          tickFormatter={(v: number) => `${v}%`}
          tick={{ fontSize: 12, fill: "var(--color-ink-muted)" }}
          tickLine={false}
          axisLine={false}
          width={48}
        />
        <YAxis
          yAxisId="s"
          orientation="right"
          domain={[0, 1]}
          ticks={[0, 0.5, 1]}
          tick={{ fontSize: 12, fill: "var(--color-ink-muted)" }}
          tickLine={false}
          axisLine={false}
          width={32}
        />
        {runs.filter((run) => Date.parse(run.ts) >= start - half).map((run) => {
          const t = Date.parse(run.ts);
          return (
            <ReferenceArea
              key={run.id}
              yAxisId="m"
              x1={Math.max(start, t - half)}
              x2={Math.min(end, t + half)}
              fill="var(--color-water)"
              fillOpacity={0.75}
              strokeOpacity={0}
              ifOverflow="hidden"
            />
          );
        })}
        <ReferenceLine yAxisId="m" y={threshold} stroke="var(--color-alert)" strokeWidth={1.5} strokeDasharray="6 6" />
        <Line
          yAxisId="m"
          data={moisture}
          dataKey="moisture"
          name="Moisture"
          type="monotone"
          stroke="var(--color-olive)"
          strokeWidth={2.5}
          dot={false}
          isAnimationActive={false}
        />
        <Line
          yAxisId="s"
          data={stress}
          dataKey="stress"
          name="Stress"
          type="monotone"
          stroke="var(--color-watch)"
          strokeWidth={2.5}
          dot={stress.length > 40 ? false : { r: 2.5, fill: "var(--color-watch)", strokeWidth: 0 }}
          isAnimationActive={false}
        />
        <Tooltip
          labelFormatter={(t) => fmtDayTime(Number(t))}
          formatter={(value, name) =>
            name === "Moisture" ? [`${Number(value).toFixed(0)}%`, name] : [Number(value).toFixed(2), name]
          }
          contentStyle={{
            background: "var(--color-surface)",
            border: "1px solid var(--color-line)",
            borderRadius: 10,
            fontSize: 13,
          }}
          cursor={{ stroke: "var(--color-line-strong)" }}
        />
      </ComposedChart>
    </ResponsiveContainer>
  );
}

export function ChartLegend() {
  return (
    <div className="mt-3 mb-1.5 flex flex-wrap gap-[18px] text-[13px] text-ink-muted">
      <span className="inline-flex items-center gap-1.5">
        <span aria-hidden className="h-[3px] w-4 bg-olive" />
        Moisture %
      </span>
      <span className="inline-flex items-center gap-1.5">
        <span aria-hidden className="h-[3px] w-4 bg-watch" />
        Stress score
      </span>
      <span className="inline-flex items-center gap-1.5">
        <span aria-hidden className="w-4 border-t-2 border-dashed border-alert" />
        Dry threshold
      </span>
      <span className="inline-flex items-center gap-1.5">
        <span aria-hidden className="size-2.5 rounded-[2px] bg-water" />
        Watering
      </span>
    </div>
  );
}
