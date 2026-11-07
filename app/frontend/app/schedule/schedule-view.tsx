"use client";

import { useState } from "react";

import { Async, ErrorState, PageBody, PageHeader, Segmented } from "@/components/common";
import { FlightList, RuleList, WeekGrid } from "@/components/schedule/schedule-parts";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import { fmtDate, isoDay } from "@/lib/format";
import { useNow, useResource } from "@/lib/hooks";
import { useEventKey } from "@/lib/socket";
import type { Schedule, ScheduleUpdate, WateringMode } from "@/lib/types";

export function ScheduleView() {
  const now = useNow();
  const refresh = useEventKey((e) => e.type === "water");
  const res = useResource("schedule", api.getSchedule, refresh);
  const beds = useResource("beds", api.listBeds, refresh);
  // An optimistic copy, used until the schedule it was based on is refetched.
  const [local, setLocal] = useState<{ basis?: Schedule; value: Schedule } | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const schedule = local && local.basis === res.data ? local.value : res.data;

  async function update(patch: ScheduleUpdate) {
    if (!schedule) return;
    const basis = res.data;
    setLocal({ basis, value: { ...schedule, ...patch } });
    setSaving(true);
    setError(null);
    try {
      setLocal({ basis, value: await api.updateSchedule(patch) });
      res.reload();
    } catch (e) {
      setLocal(null);
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setSaving(false);
    }
  }

  const mode = schedule?.mode ?? "smart";

  return (
    <PageBody>
      <PageHeader
        title="Watering schedule"
        subtitle={
          schedule
            ? `Week of ${fmtDate(`${schedule.week_start}T12:00:00`)} · ${
                mode === "smart"
                  ? "beds are watered when sensors or the drone say they need it"
                  : "every bed waters at the same set times"
              }`
            : "Loading…"
        }
        actions={
          <Segmented<WateringMode>
            label="Watering mode"
            size="md"
            value={mode}
            disabled={!schedule || saving}
            onChange={(value) => value !== mode && update({ mode: value })}
            options={[
              { value: "smart", label: "Smart (sensor + drone)" },
              { value: "fixed", label: "Fixed times" },
            ]}
          />
        }
      />

      {error && <ErrorState message={`Couldn't save: ${error}`} />}

      <Async
        res={{ ...res, data: schedule ?? undefined }}
        loading={<Skeleton className="h-[420px] rounded-card bg-sand" />}
      >
        {(data) => (
          <>
            {beds.data ? (
              <WeekGrid schedule={data} beds={beds.data} today={now ? isoDay(now) : ""} />
            ) : beds.error ? (
              <ErrorState message={beds.error} onRetry={beds.reload} />
            ) : (
              <Skeleton className="h-[420px] rounded-card bg-sand" />
            )}
            <div className="flex flex-wrap gap-5">
              <RuleList schedule={data} saving={saving} onChange={update} />
              <FlightList flights={data.flights} saving={saving} onChange={(flights) => update({ flights })} />
            </div>
          </>
        )}
      </Async>
    </PageBody>
  );
}
