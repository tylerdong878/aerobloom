import type { Bed } from "./types";

/** Peristaltic pump flow rate, litres per second. */
export const FLOW_RATE_LPS = 0.0075;

export const litersFor = (seconds: number) => seconds * FLOW_RATE_LPS;

export function gridSize(beds: Pick<Bed, "row" | "col">[]) {
  return {
    cols: Math.max(1, ...beds.map((b) => b.col + 1)),
    rows: Math.max(1, ...beds.map((b) => b.row + 1)),
  };
}

/**
 * Map-frame metres to a position over the bed grid, as percentages of its width and
 * height. Bed centers anchor the mapping, so points outside the beds (like the home pad)
 * land outside 0 to 100.
 */
export function makeProjector(beds: Bed[]) {
  if (!beds.length || beds.some((b) => b.x_m === null || b.y_m === null)) return null;
  const { cols, rows } = gridSize(beds);
  const axis = (key: "x_m" | "y_m", cell: "col" | "row", count: number) => {
    const first = beds.reduce((a, b) => (b[cell] < a[cell] ? b : a));
    const last = beds.reduce((a, b) => (b[cell] > a[cell] ? b : a));
    const span = last[cell] - first[cell];
    const metres = last[key]! - first[key]!;
    const perCell = span > 0 && metres !== 0 ? metres / span : 1;
    return (value: number) => ((first[cell] + 0.5 + (value - first[key]!) / perCell) / count) * 100;
  };
  const px = axis("x_m", "col", cols);
  const py = axis("y_m", "row", rows);
  return (x: number, y: number) => ({ left: px(x), top: py(y) });
}
