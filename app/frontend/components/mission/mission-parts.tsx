"use client";

import { PauseIcon, PlayIcon } from "lucide-react";

import { Panel } from "@/components/common";
import { ConfirmAction } from "@/components/confirm-action";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { fmtClock, fmtTimeSec } from "@/lib/format";
import { useAction } from "@/lib/hooks";
import type { LogLine, Mission, MissionStop, Telemetry } from "@/lib/types";
import { cn } from "@/lib/utils";

const RESERVE_PCT = 20;
const DRAIN_PCT_PER_MIN = 7.7;

export function TelemetryGrid({ telemetry, online }: { telemetry: Telemetry | null; online: boolean }) {
  const t = online ? telemetry : null;
  const minutesLeft = t ? Math.max(0, Math.round((t.battery_pct - RESERVE_PCT) / DRAIN_PCT_PER_MIN)) : null;
  const cells: [string, string, string?][] = [
    [
      "Battery",
      t ? `${Math.round(t.battery_pct)}%` : "—",
      !t ? "drone offline" : t.flying ? `about ${minutesLeft} min left` : "on the pad",
    ],
    ["Flight time", t ? fmtClock(t.flight_time_s) : "—"],
    ["Wi-Fi signal", t?.wifi_dbm != null ? `${t.wifi_dbm} dBm` : "—"],
    ["Board temp", t?.board_temp_c != null ? `${t.board_temp_c} °C` : "—"],
  ];
  return (
    <Panel title="Telemetry">
      <div className="grid grid-cols-2 gap-4">
        {cells.map(([label, value, hint]) => (
          <div key={label}>
            <p className="text-xs text-ink-muted">{label}</p>
            <p className="mt-1 font-mono text-[22px] font-medium tabular-nums">{value}</p>
            {hint && <p className="mt-0.5 text-xs text-ink-muted">{hint}</p>}
          </div>
        ))}
      </div>
    </Panel>
  );
}

const BADGE: Record<MissionStop["status"], string> = {
  done: "bg-ok text-white",
  current: "bg-hud text-ink",
  pending: "bg-sand text-ink-muted",
  skipped: "bg-sand text-ink-muted line-through",
};

export function FlightPlan({ mission }: { mission: Mission | null }) {
  return (
    <Panel title="Flight plan" className="flex-1">
      {!mission ? (
        <p className="text-sm text-ink-muted">No flight plan yet. Start an inspection to see the route.</p>
      ) : (
        <ol className="-mt-1">
          {mission.stops.map((stop, i) => (
            <li
              key={i}
              aria-current={stop.status === "current" ? "step" : undefined}
              className="flex items-center gap-3 border-b border-sand py-2.5 text-sm last:border-b-0"
            >
              <span
                className={cn(
                  "inline-flex size-[26px] shrink-0 items-center justify-center rounded-full text-xs font-bold",
                  BADGE[stop.status],
                )}
              >
                {stop.kind === "bed" ? stop.bed_id : "H"}
              </span>
              <span className={cn("flex-1", stop.status === "current" && "font-bold", stop.status === "skipped" && "text-ink-muted")}>
                {stop.label}
              </span>
              {stop.note && <span className="text-xs text-ink-muted">{stop.note}</span>}
            </li>
          ))}
        </ol>
      )}
    </Panel>
  );
}

export function FlightLog({ lines }: { lines: LogLine[] }) {
  return (
    <section aria-labelledby="flight-log" className="rounded-card bg-ink px-5 py-[18px] text-hud-ink">
      <h2 id="flight-log" className="mb-2.5 text-[15px] font-semibold">
        Flight log
      </h2>
      {lines.length === 0 ? (
        <p className="font-mono text-[13px] text-hud-muted">Waiting for the drone…</p>
      ) : (
        <div className="max-h-60 overflow-auto font-mono text-[13px] leading-[1.8] whitespace-nowrap">
          {lines.map((line, i) => (
            <div key={`${line.ts}-${i}`}>
              <span className="text-hud-muted">{fmtTimeSec(line.ts)}</span>
              {"  "}
              <span className="inline-block w-[7ch]">{line.source}</span>
              {line.message}
            </div>
          ))}
        </div>
      )}
    </section>
  );
}

export function MissionControls({ mission }: { mission: Mission }) {
  const send = useAction((command: Parameters<typeof api.missionCommand>[1]) =>
    api.missionCommand(mission.id, command),
  );
  const paused = mission.status === "paused";
  const landing = mission.status === "landing";
  const returning = mission.status === "returning";

  return (
    <div className="flex flex-col items-end gap-2">
      <div className="flex flex-wrap gap-2.5">
        <Button
          variant="outline"
          size="touch"
          disabled={send.pending || landing}
          onClick={() => send.run(paused ? "resume" : "pause")}
        >
          {paused ? <PlayIcon aria-hidden /> : <PauseIcon aria-hidden />}
          {paused ? "Resume" : "Pause"}
        </Button>
        <Button
          variant="outline"
          size="touch"
          disabled={send.pending || landing || returning}
          onClick={() => send.run("return_home")}
        >
          Return home
        </Button>
        <ConfirmAction
          variant="danger"
          title="Land the drone now?"
          description="It descends where it is, skipping the remaining beds. Make sure nobody is underneath."
          confirmLabel="Land now"
          pendingLabel="Landing…"
          disabled={landing}
          onConfirm={() => api.missionCommand(mission.id, "land")}
        >
          Land now
        </ConfirmAction>
      </div>
      {send.error && (
        <p role="alert" className="text-sm text-alert-text">
          {send.error}
        </p>
      )}
    </div>
  );
}

export function MissionProgress({ mission }: { mission: Mission }) {
  const pct = Math.round(mission.progress * 100);
  return (
    <div
      role="progressbar"
      aria-label="Mission progress"
      aria-valuenow={pct}
      aria-valuemin={0}
      aria-valuemax={100}
      className="h-2 overflow-hidden rounded-full bg-line"
    >
      <div className="h-full rounded-full bg-olive transition-[width] duration-500" style={{ width: `${pct}%` }} />
    </div>
  );
}
