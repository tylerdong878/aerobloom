"use client";

import { PlayIcon } from "lucide-react";

import { Dot, LoadingBlock, PageBody, PageHeader, Pill } from "@/components/common";
import { ConfirmAction } from "@/components/confirm-action";
import { CameraFeed } from "@/components/mission/camera-feed";
import { FlightLog, FlightPlan, MissionControls, MissionProgress, TelemetryGrid } from "@/components/mission/mission-parts";
import { api } from "@/lib/api";
import { fmtTime } from "@/lib/format";
import { useNow } from "@/lib/hooks";
import { droneLink, isMissionActive, useLive } from "@/lib/socket";
import type { Mission } from "@/lib/types";

function headline(mission: Mission) {
  const beds = mission.stops.filter((s) => s.kind === "bed");
  const current = mission.stops.find((s) => s.status === "current");
  if (mission.status === "landing") return "Landing";
  if (!current || current.kind === "takeoff") return "Taking off";
  if (current.kind === "home") return "Returning to the home pad";
  const n = beds.findIndex((s) => s === current) + 1;
  return mission.hover_s !== null
    ? `Inspecting Bed ${current.bed_id} (${n} of ${beds.length})`
    : `Flying to Bed ${current.bed_id} (${n} of ${beds.length})`;
}

export function MissionView() {
  const live = useLive();
  const now = useNow();
  const drone = droneLink(live, now);
  const mission = live.mission;
  const current = isMissionActive(mission) ? mission : null;

  if (!mission && !live.settled) {
    return (
      <PageBody>
        <LoadingBlock rows={2} className="max-w-md" />
      </PageBody>
    );
  }

  return (
    <PageBody>
      <PageHeader
        eyebrow={
          current
            ? `Mission #${String(current.id).padStart(4, "0")} · started ${fmtTime(current.started_at)} · ${current.name.toLowerCase()}`
            : mission
              ? `Last mission #${String(mission.id).padStart(4, "0")} · ${
                  mission.status === "complete" ? "completed" : "landed early"
                }${mission.ended_at ? ` at ${fmtTime(mission.ended_at)}` : ""}`
              : "Live mission"
        }
        title={current ? headline(current) : "No mission running"}
        badge={
          current ? (
            <Pill tone={drone.tone}>
              <Dot tone={drone.tone} />
              {drone.label}
            </Pill>
          ) : undefined
        }
        actions={current ? <MissionControls mission={current} /> : <StartMission online={drone.online} />}
      />

      {current && <MissionProgress mission={current} />}

      <div className="flex flex-wrap items-stretch gap-5">
        <section aria-label="Drone camera" className="min-w-0 flex-[999_1_640px]">
          <CameraFeed variant="full" className="h-full" />
        </section>
        <div className="flex min-w-0 flex-[1_1_360px] flex-col gap-5">
          <TelemetryGrid telemetry={live.telemetry} online={drone.online} />
          <FlightPlan mission={mission} />
        </div>
      </div>

      <FlightLog lines={live.log} />
    </PageBody>
  );
}

function StartMission({ online }: { online: boolean }) {
  return (
    <ConfirmAction
      title="Start a full garden sweep?"
      description="The drone takes off from the home pad, photographs every bed, and lands back on the pad. Keep the flight area clear."
      confirmLabel="Start inspection"
      pendingLabel="Starting…"
      disabled={!online}
      onConfirm={() => api.startMission()}
    >
      <PlayIcon aria-hidden className="fill-current" />
      {online ? "Start inspection" : "Drone offline"}
    </ConfirmAction>
  );
}
