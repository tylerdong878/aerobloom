import { cn } from "@/lib/utils";

const CIRCUMFERENCE = 2 * Math.PI * 15;

export function BatteryRing({ pct, className }: { pct: number | null; className?: string }) {
  const value = pct === null ? 0 : Math.max(0, Math.min(100, pct));
  const tone = pct === null ? "stroke-transparent" : value < 20 ? "stroke-alert" : value < 40 ? "stroke-watch" : "stroke-ok";
  return (
    <svg
      viewBox="0 0 36 36"
      role="img"
      aria-label={pct === null ? "Battery unknown" : `Battery ${Math.round(value)} percent`}
      className={cn("size-[34px] shrink-0", className)}
    >
      <circle cx="18" cy="18" r="15" fill="none" strokeWidth="3" className="stroke-line" />
      <circle
        cx="18"
        cy="18"
        r="15"
        fill="none"
        strokeWidth="3"
        strokeLinecap="round"
        strokeDasharray={`${(value / 100) * CIRCUMFERENCE} ${CIRCUMFERENCE}`}
        transform="rotate(-90 18 18)"
        className={cn("transition-[stroke-dasharray] duration-500", tone)}
      />
      <text x="18" y="21.5" textAnchor="middle" className="fill-ink font-mono text-[10px] font-medium">
        {pct === null ? "—" : Math.round(value)}
      </text>
    </svg>
  );
}
