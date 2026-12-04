// Showing what a plant type's analyses measured. The backend describes every analysis
// (its metrics, their units, how to show them), so nothing here knows any one analysis.

import type { AnalysisInfo, Metric, Outline, PlantTypeInfo } from "@/lib/client";

const CATEGORICAL_SLOTS = 8;

/** The analyses a plant type's photos get, once the plant types have loaded. */
export function analysesOf(plantTypes: PlantTypeInfo[] | undefined, plant: string): AnalysisInfo[] {
  return plantTypes?.find((type) => type.key === plant)?.analyses ?? [];
}

/**
 * The colour a metric is drawn in: its own token in globals.css when its colour means
 * something (a ripe tomato is red), otherwise a categorical slot by its position.
 */
export function metricColour(analysis: string, metric: string, position: number) {
  return `var(--viz-${analysis}-${metric}, var(--viz-cat-${(position % CATEGORICAL_SLOTS) + 1}))`;
}

/** A metric's value with its unit, such as "2,380 cm²", "90.3%" or "4". */
export function formatMetric(value: number, metric: Metric) {
  // A decimal place only where it's a meaningful share of the value
  const number = value.toLocaleString([], { maximumFractionDigits: Math.abs(value) < 100 ? 1 : 0 });
  if (!metric.unit) return number;
  return metric.unit === "%" ? `${number}%` : `${number} ${metric.unit}`;
}


/** One SVG path holding every polygon of an outline. */
export function outlinePath(outline: Outline) {
  return outline
    .map((polygon) => `M${polygon.map(([x, y]) => `${x},${y}`).join("L")}Z`)
    .join("");
}

/**
 * The gap between a chart's per-photo columns: narrower as photos add up, down to none, so
 * a long range of frequent photos still fits its card rather than spilling out of it.
 */
export function columnGap(columns: number) {
  if (columns > 120) return "gap-0";
  if (columns > 50) return "gap-px";
  return "gap-0.5";
}
