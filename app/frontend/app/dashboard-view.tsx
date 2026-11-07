"use client";

import { PlayIcon } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";

import { Async, Dot, LoadingBlock, PageBody, PageHeader, Panel, StatCard, StatGrid } from "@/components/common";
import { ConfirmAction } from "@/components/confirm-action";
import { BedForm } from "@/components/bed/bed-form";
import { RecentActivity, NodeCard } from "@/components/garden/activity";
import { GardenMap } from "@/components/garden/garden-map";
import { SelectedBed } from "@/components/garden/selected-bed";
import { WaterNow } from "@/components/garden/water-now";
import { CameraFeed } from "@/components/mission/camera-feed";
import { buttonVariants } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api";
import { fmtDayWord, fmtLiters, fmtStress, fmtTime, fmtWhen } from "@/lib/format";
import { useNow, useResource } from "@/lib/hooks";
import { droneLink, isMissionActive, useEventKey, useLive } from "@/lib/socket";
import { bedStatus } from "@/lib/status";
import type { BedSnapshot, GardenSummary } from "@/lib/types";
import { cn } from "@/lib/utils";

export function DashboardView() {
  const router = useRouter();
  const params = useSearchParams();
  const live = useLive();
  const now = useNow();

  const changeKey = useEventKey((e) => e.type === "water" || e.type === "inspect");
  const beds = useResource("beds", api.listBeds, changeKey);
  const summary = useResource("summary", api.getSummary, changeKey);
  const activity = useResource("events:recent", () => api.getEvents({ limit: 4 }), useEventKey());

  const list = beds.data ?? [];
  const neediest =
    list.find((b) => bedStatus(b) === "needs_water") ?? list.find((b) => bedStatus(b) === "watch") ?? null;
  const selected = list.find((b) => b.id === Number(params.get("bed"))) ?? neediest ?? list[0] ?? null;

  return (
    <PageBody>
      <PageHeader
        title="Garden overview"
        subtitle={
          beds.data
            ? `${list.length} beds · ${
                summary.data?.last_inspection_at
                  ? `last inspection ${fmtWhen(summary.data.last_inspection_at, now)}`
                  : "no inspections yet"
              }`
            : "Loading the garden…"
        }
        actions={
          <>
            <InspectButton />
            <WaterNow beds={list} suggested={neediest} />
            <Link href="/schedule" className={cn(buttonVariants({ variant: "outline", size: "touch" }), "hidden sm:inline-flex")}>
              Watering schedule
            </Link>
          </>
        }
      />

      {neediest && bedStatus(neediest) === "needs_water" && <AttentionBanner bed={neediest} now={now} />}

      <Stats
        beds={beds.data}
        failed={!!beds.error}
        summary={summary.data}
        reservoir={live.node?.reservoir_pct ?? null}
        now={now}
      />

      <div className="flex flex-wrap items-stretch gap-5">
        <Async
          res={beds}
          loading={
            <Panel title="Garden map" className="flex-[999_1_640px]">
              <Skeleton className="h-[360px] rounded-xl bg-sand" />
            </Panel>
          }
        >
          {(data) =>
            data.length === 0 ? (
              <Panel title="Set up your garden" className="flex-[999_1_640px]">
                <div className="bg-garden-grid flex flex-col items-start gap-4 rounded-xl p-6 sm:p-8">
                  <p className="max-w-md text-[15px]">
                    Add the beds, pots or rows you grow in. Each one gets its own moisture threshold, watering
                    time, and the drone waypoint it inspects from.
                  </p>
                  <BedForm
                    onSaved={() => {
                      beds.reload();
                      summary.reload();
                    }}
                  />
                </div>
              </Panel>
            ) : (
            <GardenMap
              beds={data}
              selectedId={selected?.id ?? null}
              onSelect={(id) => router.replace(`/?bed=${id}`, { scroll: false })}
            />
            )
          }
        </Async>

        <div className="flex min-w-0 flex-[1_1_380px] flex-col gap-5">
          {selected ? (
            <SelectedBed bed={selected} />
          ) : beds.error || beds.data?.length === 0 ? null : (
            <Panel>
              <LoadingBlock rows={6} />
            </Panel>
          )}
          <LiveCameraTile />
        </div>
      </div>

      <div className="flex flex-wrap gap-5">
        <RecentActivity res={activity} />
        <NodeCard />
      </div>
    </PageBody>
  );
}

function InspectButton() {
  const router = useRouter();
  const live = useLive();
  const now = useNow();
  const online = droneLink(live, now).online;
  if (isMissionActive(live.mission)) {
    return (
      <Link href="/mission" className={buttonVariants({ size: "touch" })}>
        <Dot tone="alert" className="animate-pulse" />
        View live mission
      </Link>
    );
  }
  return (
    <ConfirmAction
      title="Send the drone to inspect?"
      description="It takes off from the home pad, photographs every bed, and lands back on the pad. Keep the flight area clear."
      confirmLabel="Start inspection"
      pendingLabel="Starting…"
      disabled={!online}
      onConfirm={async () => {
        await api.startMission();
        router.push("/mission");
      }}
    >
      <PlayIcon aria-hidden className="fill-current" />
      {online ? "Send drone to inspect" : "Drone offline"}
    </ConfirmAction>
  );
}

function AttentionBanner({ bed, now }: { bed: BedSnapshot; now: number }) {
  return (
    <div className="flex flex-col gap-2.5 rounded-card bg-alert-soft p-3.5 md:hidden">
      <div>
        <p className="text-[13px] font-semibold text-alert-text">
          Bed {bed.id} · {bed.crop} needs water
        </p>
        <p className="mt-0.5 text-[13px] text-alert-text/85">
          Moisture {bed.moisture_pct}%, stress {fmtStress(bed.stress)}
          {bed.inspected_at && ` · ${fmtWhen(bed.inspected_at, now)}`}
        </p>
      </div>
      <ConfirmAction
        className="w-full"
        title={`Water Bed ${bed.id} now?`}
        description={`Runs the pump for ${bed.water_seconds} s on the ${bed.crop.toLowerCase()} bed.`}
        confirmLabel={`Water for ${bed.water_seconds} s`}
        onConfirm={() => api.water(bed.id, bed.water_seconds)}
      >
        Water Bed {bed.id} for {bed.water_seconds} s
      </ConfirmAction>
    </div>
  );
}

function Stats({
  beds,
  failed,
  summary,
  reservoir,
  now,
}: {
  beds?: BedSnapshot[];
  failed: boolean;
  summary?: GardenSummary;
  reservoir: number | null;
  now: number;
}) {
  if ((!beds && failed) || beds?.length === 0) {
    return (
      <StatGrid>
        <StatCard label="Beds healthy" value="—" hint={beds?.length === 0 ? "Add a bed to start" : "No bed data yet"} />
        <StatCard label="Avg soil moisture" value="—" hint="No moisture sensors yet" />
        <StatCard label="Water used today" value="—" hint={reservoir !== null ? `Reservoir at ${reservoir}%` : "No pump data yet"} />
        <StatCard label="Next inspection" value="—" hint="No schedule yet" />
      </StatGrid>
    );
  }
  if (!beds) {
    return (
      <StatGrid>
        {Array.from({ length: 4 }, (_, i) => (
          <Skeleton key={i} className="h-[110px] rounded-card bg-sand" />
        ))}
      </StatGrid>
    );
  }
  const statuses = beds.map((b) => bedStatus(b));
  const healthy = statuses.filter((s) => s === "healthy").length;
  const watch = statuses.filter((s) => s === "watch").length;
  const dry = statuses.filter((s) => s === "needs_water").length;
  const moistures = beds.flatMap((b) => (b.moisture_pct === null ? [] : [b.moisture_pct]));
  const avg = moistures.length ? Math.round(moistures.reduce((a, b) => a + b, 0) / moistures.length) : null;
  const targetLow = Math.round(beds.reduce((a, b) => a + b.threshold_pct, 0) / Math.max(1, beds.length) + 5);
  const next = summary?.next_flight;

  return (
    <StatGrid>
      <StatCard
        label="Beds healthy"
        value={healthy}
        unit={`/ ${beds.length}`}
        hint={watch || dry ? `${watch} watch · ${dry} needs water` : "Every bed looks good"}
        hintClassName={watch || dry ? "text-watch-text" : undefined}
      />
      <StatCard label="Avg soil moisture" value={avg === null ? "—" : `${avg}%`} hint={`Target ${targetLow} to 60%`} />
      <StatCard
        label="Water used today"
        value={summary ? fmtLiters(summary.water_today_l) : "—"}
        hint={
          reservoir !== null
            ? `Reservoir at ${reservoir}%`
            : summary
              ? `${summary.waterings_today} run${summary.waterings_today === 1 ? "" : "s"} today`
              : undefined
        }
      />
      <StatCard
        label="Next inspection"
        value={next ? fmtTime(next.at) : "—"}
        hint={
          next
            ? `${now ? fmtDayWord(next.at, now) : ""} · ${next.scope === "all" ? "all beds" : "flagged beds"}`
            : "No flights scheduled"
        }
      />
    </StatGrid>
  );
}

function LiveCameraTile() {
  const live = useLive();
  const now = useNow();
  const drone = droneLink(live, now);
  const flying = drone.online && live.telemetry?.flying;
  return (
    <Panel
      title="Live camera"
      headerClassName="mb-3"
      action={
        <span className="inline-flex items-center gap-2 text-[13px] text-ink-muted">
          <Dot tone={flying ? "alert" : "offline"} className={flying ? "bg-rec" : undefined} />
          {flying ? "Streaming · 720p" : drone.online ? "Idle" : "Offline"}
        </span>
      }
    >
      <Link href="/mission" aria-label="Open live mission view" className="block rounded-xl outline-none focus-visible:ring-3 focus-visible:ring-ring/40">
        <CameraFeed variant="tile" />
      </Link>
    </Panel>
  );
}
