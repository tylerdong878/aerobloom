"use client";

import { formatMetric } from "@/lib/analyses";
import type { AnalysisInfo, Inspection } from "@/lib/client";

import { BreakdownCard } from "./breakdown-card";
import type { DayAxis } from "./time";
import { TrendCard } from "./trend-card";

/**
 * What one of the bed's analyses measured over time, in the form the analysis asks for:
 * a breakdown card for parts of a whole, otherwise a trend card per metric.
 */
export function AnalysisCards({
  analysis,
  photos,
  axis,
  selectedId,
  onSelect,
}: {
  analysis: AnalysisInfo;
  // Oldest first
  photos: Inspection[];
  axis: DayAxis;
  selectedId: number | null;
  onSelect: (id: number) => void;
}) {
  if (analysis.display === "breakdown") {
    return (
      <BreakdownCard analysis={analysis} photos={photos} axis={axis} selectedId={selectedId} onSelect={onSelect} />
    );
  }

  const note = photos.find((photo) => photo.id === selectedId)?.analyses[analysis.key]?.note;
  return analysis.metrics.map((metric) => (
    <TrendCard
      key={metric.key}
      title={analysis.metrics.length === 1 ? analysis.label : `${analysis.label}: ${metric.label}`}
      points={photos.flatMap((photo) => {
        const value = photo.analyses[analysis.key]?.metrics[metric.key];
        return value == null ? [] : [{ t: Date.parse(photo.ts), value, id: photo.id }];
      })}
      format={(value) => formatMetric(value, metric)}
      note={note}
      axis={axis}
      selectedId={selectedId}
      onSelect={onSelect}
    />
  ));
}
