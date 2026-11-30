import type { DotItemDotProps } from "recharts";

/**
 * For a recharts Line's `dot`: a dot only on a point with no value on either side. A line
 * alone draws nothing there, such as the first stretch of live readings, or one between
 * gaps. Every other point stays a plain line.
 */
export function LoneDot({ cx, cy, index, points, stroke }: DotItemDotProps) {
  const has = (i: number) => points[i]?.value != null;
  if (cx === undefined || cy === undefined || !has(index) || has(index - 1) || has(index + 1)) {
    return <g />;
  }
  return <circle cx={cx} cy={cy} r={3} fill={stroke} />;
}
