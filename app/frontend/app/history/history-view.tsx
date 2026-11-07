"use client";

import { DownloadIcon } from "lucide-react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";

import { Async, EmptyState, ErrorState, LoadingBlock, PageBody, PageHeader } from "@/components/common";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import { fmtDayTime } from "@/lib/format";
import { useResource } from "@/lib/hooks";
import { useEventKey } from "@/lib/socket";
import { EVENT_LOOK } from "@/lib/status";
import type { EventType, HistoryEvent } from "@/lib/types";
import { cn } from "@/lib/utils";

const FILTERS: { value: EventType | null; label: string }[] = [
  { value: null, label: "All" },
  { value: "inspect", label: "Inspections" },
  { value: "water", label: "Watering" },
  { value: "alert", label: "Alerts" },
  { value: "flight", label: "Flights" },
];

const PAGE_SIZE = 25;

export function HistoryView() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const raw = params.get("type");
  const type = FILTERS.some((f) => f.value === raw) ? (raw as EventType) : undefined;

  const refresh = useEventKey((e) => !type || e.type === type);
  const first = useResource(`events:${type ?? "all"}`, () => api.getEvents({ type, limit: PAGE_SIZE }), refresh);
  const [more, setMore] = useState<{ key: string; items: HistoryEvent[]; cursor: string | null } | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);
  const [moreError, setMoreError] = useState<string | null>(null);

  const key = type ?? "all";
  const extra = more?.key === key ? more : null;
  const seen = new Set(first.data?.items.map((e) => e.id));
  const items = [...(first.data?.items ?? []), ...(extra?.items.filter((e) => !seen.has(e.id)) ?? [])];
  const cursor = extra ? extra.cursor : (first.data?.next_cursor ?? null);

  async function loadMore() {
    if (!cursor) return;
    setLoadingMore(true);
    setMoreError(null);
    try {
      const page = await api.getEvents({ type, cursor, limit: PAGE_SIZE });
      setMore({ key, items: [...(extra?.items ?? []), ...page.items], cursor: page.next_cursor });
    } catch (e) {
      setMoreError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoadingMore(false);
    }
  }

  return (
    <PageBody>
      <PageHeader
        title="History"
        subtitle="Every flight, inspection, watering run and alert"
        actions={
          <Button variant="outline" size="touch" disabled={!first.data?.items.length} onClick={() => api.downloadEventsCsv(type)}>
            <DownloadIcon aria-hidden />
            Export CSV
          </Button>
        }
      />

      <div role="group" aria-label="Filter events" className="flex flex-wrap gap-2">
        {FILTERS.map((f) => {
          const active = (f.value ?? undefined) === type;
          return (
            <button
              key={f.label}
              type="button"
              aria-pressed={active}
              onClick={() => router.replace(f.value ? `${pathname}?type=${f.value}` : pathname, { scroll: false })}
              className={cn(
                "min-h-10 rounded-full border px-4 text-sm font-semibold transition-colors outline-none focus-visible:ring-3 focus-visible:ring-ring/40",
                active ? "border-olive bg-olive text-surface" : "border-line-strong bg-surface text-ink hover:bg-sand/60",
              )}
            >
              {f.label}
            </button>
          );
        })}
      </div>

      <section aria-label="Events" className="rounded-card border border-line bg-surface px-5 py-2">
        <Async
          res={first}
          loading={<LoadingBlock rows={8} className="py-4" />}
          isEmpty={(page) => page.items.length === 0}
          empty={<EmptyState title="No events yet" className="my-3">Nothing matches this filter so far.</EmptyState>}
        >
          {() => (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[760px] border-collapse text-sm">
                <thead>
                  <tr className="text-left text-xs text-ink-muted">
                    <th className="py-3 font-semibold">Time</th>
                    <th className="py-3 font-semibold">Type</th>
                    <th className="py-3 font-semibold">Bed</th>
                    <th className="py-3 font-semibold">Details</th>
                    <th className="py-3 font-semibold">Result</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((e) => (
                    <tr key={e.id} className="border-t border-sand">
                      <td className="py-3.5 pr-3 font-mono text-[13px] whitespace-nowrap text-ink-muted">{fmtDayTime(e.ts)}</td>
                      <td className="py-3.5 pr-3">
                        <span className={cn("rounded-full px-2.5 py-1 text-xs font-semibold whitespace-nowrap", EVENT_LOOK[e.type].pill)}>
                          {EVENT_LOOK[e.type].label}
                        </span>
                      </td>
                      <td className="py-3.5 pr-3 whitespace-nowrap">{e.bed_id ? `Bed ${e.bed_id}` : "All"}</td>
                      <td className="py-3.5 pr-3">{e.detail}</td>
                      <td className="py-3.5 font-semibold whitespace-nowrap">{e.result}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Async>
      </section>

      {moreError && <ErrorState message={moreError} onRetry={loadMore} />}
      {first.data && cursor && (
        <div className="flex justify-center">
          <Button variant="outline" size="touch" disabled={loadingMore} onClick={loadMore}>
            {loadingMore ? "Loading…" : "Load older events"}
          </Button>
        </div>
      )}
    </PageBody>
  );
}
