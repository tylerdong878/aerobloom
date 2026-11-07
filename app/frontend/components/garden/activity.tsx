"use client";

import Link from "next/link";

import { Async, Dot, EmptyState, LoadingBlock, Meter, Metric, Panel } from "@/components/common";
import { fmtAgo, fmtTime } from "@/lib/format";
import { useNow } from "@/lib/hooks";
import { nodeLink, useLive } from "@/lib/socket";
import { eventDot } from "@/lib/status";
import type { EventPage, HistoryEvent } from "@/lib/types";
import { cn } from "@/lib/utils";

export function activityText(event: HistoryEvent) {
  const bed = event.bed_id ? `Bed ${event.bed_id}` : "";
  if (event.type === "inspect") {
    const stress = event.detail.match(/stress ([\d.]+)/)?.[1];
    const verb = event.result === "Flagged" ? "flagged" : `inspected, ${event.result.toLowerCase()}`;
    return `${bed} ${verb}${stress ? `, stress ${stress}` : ""}`;
  }
  if (event.type === "water") {
    const m = event.detail.match(/(\d+) s run, ([\d.]+) L/);
    return m ? `${bed} watered for ${m[1]} s (${Number(m[2]).toFixed(1)} L)` : `${bed} watered`;
  }
  if (event.type === "alert") {
    const what = event.detail.charAt(0).toLowerCase() + event.detail.slice(1);
    return event.result === "Watching" ? `${bed} on watch: ${what}` : `${bed} flagged: ${what}`;
  }
  return event.detail;
}

export function RecentActivity({ res }: { res: { data?: EventPage; error?: string; reload: () => void } }) {
  return (
    <Panel
      title="Recent activity"
      className="flex-[999_1_560px]"
      headerClassName="mb-2"
      action={
        <Link href="/history" className="text-sm font-semibold">
          View all
        </Link>
      }
    >
      <Async
        res={res}
        loading={<LoadingBlock rows={4} className="py-3" />}
        isEmpty={(page) => page.items.length === 0}
        empty={<EmptyState title="Nothing yet">Inspections, watering runs and alerts show up here.</EmptyState>}
      >
        {(page) => (
          <ul>
            {page.items.map((event) => (
              <li key={event.id} className="flex items-center gap-3 border-b border-sand py-3 text-sm last:border-b-0">
                <Dot className={cn("size-[9px]", eventDot(event))} />
                <span className="min-w-0 flex-1">{activityText(event)}</span>
                <span className="font-mono text-xs text-ink-muted">{fmtTime(event.ts)}</span>
              </li>
            ))}
          </ul>
        )}
      </Async>
    </Panel>
  );
}

export function NodeCard() {
  const live = useLive();
  const now = useNow();
  const link = nodeLink(live, now);
  const node = live.node;

  return (
    <Panel
      title="Irrigation node"
      className="flex-[1_1_380px]"
      action={
        <Link href="/monitoring" className="text-sm font-semibold">
          Raw readings
        </Link>
      }
    >
      {!node ? (
        !live.settled ? (
          <LoadingBlock rows={3} />
        ) : (
          <p className="rounded-xl bg-sand px-4 py-3 text-sm text-sand-text">
            No reading from the Caretaker yet. Check that the ESP32 is powered and on WiFi.
          </p>
        )
      ) : (
        <>
          {!link.online && (
            <p role="status" className="mb-4 rounded-xl bg-sand px-4 py-2.5 text-sm text-sand-text">
              Offline: last heartbeat {node.heartbeat_at ? fmtAgo(node.heartbeat_at, now) : "unknown"}.
            </p>
          )}
          <div className="grid grid-cols-2 gap-3.5">
            <div>
              <p className="text-xs text-ink-muted">Reservoir</p>
              <p className="mt-1 mb-1.5 text-lg font-semibold tabular-nums">
                {node.reservoir_pct === null ? "Not wired" : `${node.reservoir_pct}%`}
              </p>
              {node.reservoir_pct !== null && (
                <Meter value={node.reservoir_pct} barClassName={node.reservoir_pct < 15 ? "bg-alert" : "bg-olive"} />
              )}
            </div>
            <Metric
              label="Pump"
              value={
                node.pump === null ? "Not wired" : node.pump === "running" ? `Running · Bed ${node.pump_bed_id}` : "Idle"
              }
              className="[&>p:nth-child(2)]:text-lg"
            />
            <Metric
              label="Last heartbeat"
              mono
              value={node.heartbeat_at ? fmtAgo(node.heartbeat_at, now) : "—"}
              className="[&>p:nth-child(2)]:text-lg"
            />
            <Metric
              label="Solar battery"
              value={node.battery_v === null ? "Not wired" : `${node.battery_v.toFixed(1)} V`}
              className="[&>p:nth-child(2)]:text-lg"
            />
          </div>
          <p className="mt-4 border-t border-line pt-3 text-[13px] text-ink-muted">
            Air <span className="font-mono text-ink">{node.temp_c === null ? "—" : `${node.temp_c.toFixed(1)} °C`}</span>
            {" · "}humidity{" "}
            <span className="font-mono text-ink">{node.humidity_pct === null ? "—" : `${Math.round(node.humidity_pct)}%`}</span>
            {" · "}
            {node.device_id}
          </p>
        </>
      )}
    </Panel>
  );
}
