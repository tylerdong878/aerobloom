"use client";

import Link from "next/link";

import { PlantCluster } from "@/components/art";
import { BedForm } from "@/components/bed/bed-form";
import { ImportPhotos } from "@/components/bed/import-photos";
import { Async, EmptyState, Meter, PageBody, PageHeader, StatusPill } from "@/components/common";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import { fmtStress, fmtWhen } from "@/lib/format";
import { useNow, useResource } from "@/lib/hooks";
import { useEventKey } from "@/lib/socket";
import { bedStatus, STATUS_LOOK } from "@/lib/status";

export function BedsView() {
  const now = useNow();
  const beds = useResource("beds", api.listBeds, useEventKey((e) => e.type !== "flight"));

  return (
    <PageBody>
      <PageHeader
        title="Beds"
        subtitle="Soil moisture from the Caretaker, stress from the latest inspection photo"
        actions={
          beds.data ? (
            <>
              {beds.data.length > 0 && <ImportPhotos beds={beds.data} onDone={beds.reload} />}
              <BedForm onSaved={beds.reload} />
            </>
          ) : undefined
        }
      />
      <Async
        res={beds}
        isEmpty={(list) => list.length === 0}
        empty={
          <EmptyState title="No beds yet" className="border border-line bg-surface py-12">
            Add each raised bed, pot or row you want the drone to inspect and the Caretaker to water.
          </EmptyState>
        }
        loading={
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {Array.from({ length: 6 }, (_, i) => (
              <Skeleton key={i} className="h-[188px] rounded-card bg-sand" />
            ))}
          </div>
        }
      >
        {(list) => (
          <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {list.map((bed) => {
              const status = bedStatus(bed);
              return (
                <li key={bed.id}>
                  <Link
                    href={`/beds/${bed.id}`}
                    className="flex h-full flex-col gap-3.5 rounded-card border border-line bg-surface p-5 text-ink transition-colors outline-none hover:border-line-strong hover:text-ink focus-visible:ring-3 focus-visible:ring-ring/40"
                  >
                    <span className="flex items-start justify-between gap-3">
                      <span>
                        <span className="block text-lg font-bold">{bed.crop}</span>
                        <span className="text-[13px] text-ink-muted">
                          Bed {bed.id} · {bed.plant_count} plants
                        </span>
                      </span>
                      <StatusPill status={status} />
                    </span>
                    <PlantCluster status={status} count={Math.min(3, bed.plant_count)} />
                    <span className="flex flex-col gap-1.5">
                      <span className="flex justify-between text-xs text-ink-muted">
                        <span>Soil moisture · dry under {bed.threshold_pct}%</span>
                        <span className="font-mono text-ink">
                          {bed.moisture_pct === null ? "No sensor yet" : `${bed.moisture_pct}%`}
                        </span>
                      </span>
                      <Meter value={bed.moisture_pct ?? 0} barClassName={status ? STATUS_LOOK[status].bar : undefined} />
                    </span>
                    <span className="text-[13px] text-ink-muted">
                      {bed.inspected_at ? (
                        <>
                          Stress <span className="font-mono text-ink">{fmtStress(bed.stress)}</span> · inspected{" "}
                          {fmtWhen(bed.inspected_at, now)}
                        </>
                      ) : (
                        "Not inspected yet"
                      )}
                      {bed.waypoint && (
                        <>
                          {" · "}
                          <span className="font-mono">{bed.waypoint}</span>
                        </>
                      )}
                    </span>
                  </Link>
                </li>
              );
            })}
          </ul>
        )}
      </Async>
    </PageBody>
  );
}
