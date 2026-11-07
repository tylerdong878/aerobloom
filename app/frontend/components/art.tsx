import type { BedStatus } from "@/lib/types";
import { cn } from "@/lib/utils";

export function Logo({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" fill="none" strokeWidth="1.6" aria-hidden className={cn("stroke-olive", className)}>
      <circle cx="7" cy="7" r="4" />
      <circle cx="25" cy="7" r="4" />
      <circle cx="7" cy="25" r="4" />
      <circle cx="25" cy="25" r="4" />
      <path d="M10 10l3 3M22 10l-3 3M10 22l3-3M22 22l-3-3" />
      <path
        d="M16 22c-4 0-5.5-4-5.5-8 3.5 0 5.5 1.5 5.5 4.5 0-3 2-4.5 5.5-4.5 0 4-1.5 8-5.5 8z"
        className="fill-ok stroke-none"
      />
    </svg>
  );
}

export function DroneGlyph({ className, title }: { className?: string; title?: string }) {
  return (
    <svg
      viewBox="0 0 40 40"
      fill="none"
      strokeWidth="1.6"
      role={title ? "img" : undefined}
      aria-label={title}
      aria-hidden={title ? undefined : true}
      className={cn("stroke-ink", className)}
    >
      <circle cx="9" cy="9" r="6" />
      <circle cx="31" cy="9" r="6" />
      <circle cx="9" cy="31" r="6" />
      <circle cx="31" cy="31" r="6" />
      <path d="M13 13l4 4M27 13l-4 4M13 27l4-4M27 27l-4-4" />
      <rect x="15" y="15" width="10" height="10" rx="2" className="fill-olive" />
      <circle cx="20" cy="20" r="1.8" className="fill-watch stroke-none" />
    </svg>
  );
}

const LEAVES: Record<BedStatus, [string, string]> = {
  healthy: ["fill-leaf-ok", "fill-leaf-ok-dark"],
  watch: ["fill-leaf-watch", "fill-leaf-watch-dark"],
  needs_water: ["fill-leaf-dry", "fill-leaf-dry-dark"],
};

export function PlantCluster({ status, count = 3 }: { status: BedStatus | null; count?: number }) {
  const [leaf, dark] = LEAVES[status ?? "healthy"];
  return (
    <span className="flex gap-2.5 py-0.5" aria-hidden>
      {Array.from({ length: count }, (_, i) => (
        <svg key={i} viewBox="0 0 30 30" className="size-[30px]">
          <circle cx="15" cy="15" r="11" className={leaf} />
          <circle cx="10" cy="11" r="6" className={dark} />
          <circle cx="20" cy="12" r="6" className={dark} />
          <circle cx="15" cy="20" r="5" className={dark} />
        </svg>
      ))}
    </span>
  );
}

/** Top-down canopy, standing in for camera frames when there is no real image. */
export function CanopyScene({
  seed = 0,
  stress = 0.2,
  className,
  drift,
}: {
  seed?: number;
  stress?: number;
  className?: string;
  drift?: boolean;
}) {
  const r = (i: number) => {
    const x = Math.sin(seed * 12.9898 + i * 78.233) * 43758.5453;
    return x - Math.floor(x);
  };
  const dry = stress >= 0.6 ? 3 : stress >= 0.35 ? 2 : 0;
  return (
    <svg viewBox="0 0 800 520" preserveAspectRatio="xMidYMid slice" aria-hidden className={cn("absolute inset-0 size-full", className)}>
      <rect width="800" height="520" className="fill-feed" />
      <g className={drift ? "animate-[canopy-drift_14s_ease-in-out_infinite_alternate]" : undefined}>
        <circle cx={90 + r(1) * 40} cy={80} r="90" className="fill-canopy-1" />
        <circle cx={700} cy={430 - r(2) * 40} r="120" className="fill-canopy-1" />
        <circle cx={680 - r(3) * 60} cy="90" r="70" className="fill-canopy-2" />
        <circle cx={400 + (r(4) - 0.5) * 40} cy="260" r="150" className="fill-canopy-3" />
        <circle cx={350 + (r(5) - 0.5) * 30} cy="220" r="80" className="fill-canopy-4" />
        <circle cx={460 + (r(6) - 0.5) * 30} cy="230" r="76" className="fill-canopy-5" />
        <circle cx={400 + (r(7) - 0.5) * 30} cy="320" r="66" className="fill-canopy-4" />
        {dry > 0 && <circle cx="470" cy="310" r={18 + dry * 4} className="fill-canopy-6" />}
        {dry > 1 && <circle cx="330" cy="300" r="18" className="fill-canopy-6" />}
        {dry > 2 && <circle cx="420" cy="190" r="14" className="fill-canopy-6" />}
        <circle cx={150} cy={420 + r(8) * 30} r="70" className="fill-canopy-1" />
      </g>
    </svg>
  );
}
