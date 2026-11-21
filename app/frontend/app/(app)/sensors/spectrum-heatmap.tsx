"use client";

import { useEffect, useRef, useState } from "react";

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

import type { Row, TimeFormat } from "./history";

// Seven classes of one blue, light to dark (dark to light in dark mode): app/globals.css
const STEPS = 7;
const ROW_PX = 14;
// The least room an x-axis label gets, so labels never run together on a phone
const LABEL_PX = 64;

/**
 * Each light channel's counts over time, one row per channel and one column per stretch,
 * on one shared scale. Sunrise, sunset, cloud and lamps show as bands across the rows.
 * Hovering a cell reads it out above the grid; the table view has every value.
 */
export function SpectrumHeatmap({
  rows,
  channelsNm,
  time,
}: {
  rows: Row[];
  channelsNm: number[];
  time: TimeFormat;
}) {
  const channels = [
    ...channelsNm.map((nm, index) => ({ label: `${nm} nm`, value: (row: Row) => row.spectrum?.[index] ?? null })),
    { label: "NIR", value: (row: Row) => row.light_nir },
  ];
  const values = rows.flatMap((row) => channels.map((channel) => channel.value(row)));
  const max = Math.max(1, ...values.filter((value): value is number => value !== null));
  const step = (value: number) => Math.min(STEPS, Math.floor((value / max) * STEPS) + 1);

  const [hovered, setHovered] = useState<{ column: number; channel: number } | null>(null);
  const hoveredRow = hovered ? rows[hovered.column] : null;
  const hoveredValue = hovered && hoveredRow ? channels[hovered.channel].value(hoveredRow) : null;

  function track(event: React.PointerEvent<SVGSVGElement>) {
    const box = event.currentTarget.getBoundingClientRect();
    const column = Math.floor(((event.clientX - box.left) / box.width) * rows.length);
    const channel = Math.floor(((event.clientY - box.top) / box.height) * channels.length);
    if (column >= 0 && column < rows.length && channel >= 0 && channel < channels.length) {
      setHovered({ column, channel });
    }
  }

  const axis = useRef<HTMLDivElement>(null);
  const width = useWidth(axis);
  const allTicks = time.ticks(rows);
  const every = Math.max(1, Math.ceil(allTicks.length / Math.max(1, Math.floor(width / LABEL_PX))));
  const ticks = allTicks.filter((_, index) => index % every === 0);
  const first = rows[0]?.t ?? 0;
  const span = Math.max(1, (rows.at(-1)?.t ?? 0) - first);

  return (
    <Card size="sm">
      <CardHeader>
        <CardTitle>Light spectrum</CardTitle>
        <CardDescription>
          AS7341 channels, raw counts.{" "}
          <span className="tabular-nums" aria-live="polite">
            {hoveredRow
              ? `${channels[hovered!.channel].label}: ${
                  hoveredValue === null ? "no readings" : `${Math.round(hoveredValue).toLocaleString()} counts`
                }, ${time.stretch(hoveredRow.t)}`
              : "Point at a cell to read it."}
          </span>
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        <div className="grid grid-cols-[3.5rem_1fr] gap-x-2">
          <div className="flex flex-col text-xs text-muted-foreground">
            {channels.map((channel) => (
              <span key={channel.label} className="flex items-center" style={{ height: ROW_PX }}>
                {channel.label}
              </span>
            ))}
          </div>
          <svg
            role="img"
            aria-label="Light spectrum over time. The table view below has every value."
            className="w-full touch-none"
            style={{ height: ROW_PX * channels.length }}
            viewBox={`0 0 ${rows.length} ${channels.length}`}
            preserveAspectRatio="none"
            onPointerMove={track}
            onPointerLeave={() => setHovered(null)}
          >
            {rows.map((row, column) =>
              channels.map((channel, index) => {
                const value = channel.value(row);
                if (value === null) return null; // no readings: the card shows through
                return (
                  <rect
                    key={`${column}-${index}`}
                    x={column}
                    y={index + 0.08}
                    width={1}
                    height={0.84}
                    fill={`var(--viz-heat-${step(value)})`}
                  />
                );
              }),
            )}
            {hovered && (
              <rect
                x={hovered.column}
                y={hovered.channel + 0.04}
                width={1}
                height={0.92}
                fill="none"
                stroke="var(--foreground)"
                strokeWidth={2}
                vectorEffect="non-scaling-stroke"
              />
            )}
          </svg>
          <div />
          <div ref={axis} className="relative mt-1.5 h-4 text-xs text-muted-foreground">
            {ticks.map((tick) => {
              const at = (tick - first) / span;
              // Labels at the very ends line up with the edge instead of hanging past it
              const shift = at < 0.04 ? "" : at > 0.96 ? "-translate-x-full" : "-translate-x-1/2";
              return (
                <span
                  key={tick}
                  className={`absolute tabular-nums whitespace-nowrap ${shift}`}
                  style={{ left: `${at * 100}%` }}
                >
                  {time.tick(tick)}
                </span>
              );
            })}
          </div>
        </div>
        <Legend max={max} />
      </CardContent>
    </Card>
  );
}

/** The element's width in pixels, kept current as it resizes. 0 before it's measured. */
function useWidth(ref: React.RefObject<HTMLElement | null>) {
  const [width, setWidth] = useState(0);
  useEffect(() => {
    const element = ref.current;
    if (!element) return;
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    observer.observe(element);
    return () => observer.disconnect();
  }, [ref]);
  return width;
}

function Legend({ max }: { max: number }) {
  return (
    <div className="flex items-center gap-2 text-xs text-muted-foreground">
      <span className="tabular-nums">0</span>
      <div className="flex gap-0.5" aria-hidden>
        {Array.from({ length: STEPS }, (_, index) => (
          <span key={index} className="h-2.5 w-6 rounded-sm" style={{ background: `var(--viz-heat-${index + 1})` }} />
        ))}
      </div>
      <span className="tabular-nums">{Math.round(max).toLocaleString()} counts</span>
    </div>
  );
}
