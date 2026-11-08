"use client";

import { Async, EmptyState, LoadingBlock, Panel } from "@/components/common";
import { Button } from "@/components/ui/button";
import { Slider } from "@/components/ui/slider";
import { Switch } from "@/components/ui/switch";
import { fmtDate, fmtLiters, fmtTime } from "@/lib/format";
import { litersFor } from "@/lib/garden";
import type { BedSettings, WateringRun, WateringTrigger } from "@/lib/types";

type Res<T> = { data?: T; error?: string; reload: () => void };

export function AutoWaterForm({
  draft,
  onChange,
  dirty,
  saving,
  saved,
  error,
  onSave,
  onReset,
  maxRuns,
}: {
  draft: BedSettings;
  onChange: (patch: Partial<BedSettings>) => void;
  dirty: boolean;
  saving: boolean;
  saved: boolean;
  error: string | null;
  onSave: () => void;
  onReset: () => void;
  maxRuns: number | null;
}) {
  const single = (value: number | readonly number[]) => (Array.isArray(value) ? value[0] : (value as number));
  return (
    <Panel className="flex flex-[1_1_360px] flex-col gap-[18px]">
      <div className="flex items-center justify-between gap-3">
        <h2 id="auto-water" className="text-lg font-bold">
          Auto watering
        </h2>
        <Switch
          size="lg"
          aria-labelledby="auto-water"
          checked={draft.auto_water}
          onCheckedChange={(checked) => onChange({ auto_water: checked })}
          className="data-checked:bg-ok data-unchecked:bg-line-strong"
        />
      </div>

      <div className={draft.auto_water ? undefined : "opacity-60"}>
        <div className="flex justify-between text-sm font-semibold">
          <span id="threshold-label">Water when moisture drops below</span>
          <span className="font-mono">{draft.threshold_pct}%</span>
        </div>
        <Slider
          aria-labelledby="threshold-label"
          className="mt-3"
          min={15}
          max={50}
          step={1}
          value={[draft.threshold_pct]}
          onValueChange={(v) => onChange({ threshold_pct: single(v) })}
        />
      </div>

      <div>
        <div className="flex justify-between text-sm font-semibold">
          <span id="duration-label">Run pump for</span>
          <span className="font-mono">{draft.water_seconds} s</span>
        </div>
        <Slider
          aria-labelledby="duration-label"
          className="mt-3"
          min={10}
          max={90}
          step={5}
          value={[draft.water_seconds]}
          onValueChange={(v) => onChange({ water_seconds: single(v) })}
        />
        <p className="mt-2 text-xs text-ink-muted">About {fmtLiters(litersFor(draft.water_seconds))} at the current flow rate</p>
      </div>

      <p className="rounded-btn bg-bg px-3.5 py-3 text-[13px] leading-normal text-ink-muted">
        Safety limits: at most {maxRuns ?? 3} runs a day per bed, and the pump stops if the reservoir falls under 10%.
      </p>

      {error && (
        <p role="alert" className="text-sm text-alert-text">
          {error}
        </p>
      )}

      <div className="mt-auto flex flex-wrap items-center gap-2.5">
        <Button size="touch" disabled={!dirty || saving} onClick={onSave}>
          {saving ? "Saving…" : "Save changes"}
        </Button>
        {dirty && !saving && (
          <Button variant="ghost" size="touch" onClick={onReset}>
            Discard
          </Button>
        )}
        {saved && !dirty && (
          <span role="status" className="text-sm text-ok-text">
            Saved
          </span>
        )}
      </div>
    </Panel>
  );
}

const TRIGGER: Record<WateringTrigger, string> = {
  schedule: "Schedule",
  drone: "Drone flag",
  manual: "Manual",
  sensor: "Sensor",
};

export function WateringTable({ res }: { res: Res<WateringRun[]> }) {
  return (
    <Panel title="Watering history" headerClassName="mb-2.5">
      <Async
        res={res}
        loading={<LoadingBlock rows={3} />}
        isEmpty={(list) => list.length === 0}
        empty={<EmptyState title="No watering in the last 30 days" />}
      >
        {(list) => (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[560px] border-collapse text-sm">
              <thead>
                <tr className="text-left text-xs text-ink-muted">
                  <th className="py-2 font-semibold">When</th>
                  <th className="py-2 font-semibold">Trigger</th>
                  <th className="py-2 font-semibold">Duration</th>
                  <th className="py-2 font-semibold">Moisture before → after</th>
                </tr>
              </thead>
              <tbody>
                {list.slice(0, 10).map((run) => (
                  <tr key={run.id} className="border-t border-sand">
                    <td className="py-3">
                      {fmtDate(run.ts)}, <span className="font-mono">{fmtTime(run.ts)}</span>
                    </td>
                    <td>{TRIGGER[run.trigger]}</td>
                    <td className="font-mono">
                      {run.seconds} s <span className="text-ink-muted">· {run.liters.toFixed(2)} L</span>
                    </td>
                    <td className="font-mono">
                      {run.moisture_before ?? "—"}% → {run.moisture_after ?? "—"}%
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Async>
    </Panel>
  );
}
