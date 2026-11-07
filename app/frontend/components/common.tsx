import { AlertTriangleIcon, InboxIcon, UnplugIcon } from "lucide-react";
import { useId, type ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import type { ErrorKind } from "@/lib/errors";
import type { Tone } from "@/lib/socket";
import { STATUS_LOOK } from "@/lib/status";
import type { BedStatus } from "@/lib/types";
import { cn } from "@/lib/utils";

export function Panel({
  title,
  action,
  children,
  className,
  headerClassName,
}: {
  title?: ReactNode;
  action?: ReactNode;
  children: ReactNode;
  className?: string;
  headerClassName?: string;
}) {
  const id = useId();
  return (
    <section
      aria-labelledby={title ? id : undefined}
      className={cn("min-w-0 rounded-card border border-line bg-surface p-5", className)}
    >
      {title && (
        <div className={cn("mb-4 flex flex-wrap items-center justify-between gap-3", headerClassName)}>
          <h2 id={id} className="text-lg font-bold">
            {title}
          </h2>
          {action}
        </div>
      )}
      {children}
    </section>
  );
}

export function PageHeader({
  title,
  eyebrow,
  subtitle,
  badge,
  actions,
}: {
  title: ReactNode;
  eyebrow?: ReactNode;
  subtitle?: ReactNode;
  badge?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0">
        {eyebrow && <p className="mb-1 text-[13px] text-ink-muted">{eyebrow}</p>}
        <div className="flex flex-wrap items-center gap-3">
          <h1 className="text-[26px] font-bold tracking-[-0.02em] sm:text-[28px]">{title}</h1>
          {badge}
        </div>
        {subtitle && <p className="mt-1 text-sm text-ink-muted">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap gap-2.5">{actions}</div>}
    </div>
  );
}

export function PageBody({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <main className={cn("mx-auto flex w-full max-w-[1360px] flex-col gap-5 px-4 pt-5 pb-10 sm:px-7 sm:pt-6", className)}>
      {children}
    </main>
  );
}

export function StatCard({
  label,
  value,
  unit,
  hint,
  hintClassName,
  valueClassName,
}: {
  label: string;
  value: ReactNode;
  unit?: ReactNode;
  hint?: ReactNode;
  hintClassName?: string;
  valueClassName?: string;
}) {
  return (
    <div className="rounded-card border border-line bg-surface px-[18px] py-4">
      <p className="text-[13px] text-ink-muted">{label}</p>
      <p className={cn("mt-1.5 text-[28px] leading-tight font-bold tabular-nums", valueClassName)}>
        {value}
        {unit && <span className="ml-1 text-base font-medium text-ink-muted">{unit}</span>}
      </p>
      {hint && <p className={cn("mt-1 text-[13px] text-ink-muted", hintClassName)}>{hint}</p>}
    </div>
  );
}

export function StatGrid({ children, min = 220 }: { children: ReactNode; min?: 200 | 220 }) {
  return (
    <div
      className={cn(
        "grid gap-3.5",
        min === 220
          ? "grid-cols-2 lg:grid-cols-[repeat(auto-fit,minmax(220px,1fr))]"
          : "grid-cols-2 lg:grid-cols-[repeat(auto-fit,minmax(200px,1fr))]",
      )}
    >
      {children}
    </div>
  );
}

const TONE_DOT: Record<Tone, string> = {
  ok: "bg-ok",
  watch: "bg-watch",
  alert: "bg-alert",
  water: "bg-water-text",
  offline: "bg-path",
};

const TONE_PILL: Record<Tone, string> = {
  ok: "bg-ok-soft text-ok-text",
  watch: "bg-watch-soft text-watch-text",
  alert: "bg-alert-soft text-alert-text",
  water: "bg-water-soft text-water-text",
  offline: "bg-sand text-sand-text",
};

export function Dot({ className, tone }: { className?: string; tone?: Tone }) {
  return (
    <span
      aria-hidden
      className={cn("inline-block size-2 shrink-0 rounded-full", tone && TONE_DOT[tone], className)}
    />
  );
}

export function Pill({ tone, children, className }: { tone: Tone; children: ReactNode; className?: string }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-[13px] font-semibold whitespace-nowrap",
        TONE_PILL[tone],
        className,
      )}
    >
      {children}
    </span>
  );
}

export function StatusPill({ status, className }: { status: BedStatus | null; className?: string }) {
  if (!status) return <Pill tone="offline" className={className}>No data</Pill>;
  const look = STATUS_LOOK[status];
  return <span className={cn("inline-flex rounded-full px-3 py-1.5 text-[13px] font-semibold whitespace-nowrap", look.pill, className)}>{look.label}</span>;
}

/** Bordered pill with a status dot, used for live connections. */
export function LinkPill({ tone, children, className }: { tone: Tone; children: ReactNode; className?: string }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-2 rounded-full border border-line px-3 py-1.5 text-[13px] whitespace-nowrap",
        tone === "offline" ? "bg-sand text-sand-text" : "text-ink",
        className,
      )}
    >
      <Dot tone={tone} />
      {children}
    </span>
  );
}

export function StatusLegend({ className }: { className?: string }) {
  return (
    <div className={cn("flex flex-wrap items-center gap-3.5 text-[13px] text-ink-muted", className)}>
      {(Object.keys(STATUS_LOOK) as BedStatus[]).map((s) => (
        <span key={s} className="inline-flex items-center gap-1.5">
          <Dot className={cn("size-[9px]", STATUS_LOOK[s].dot)} />
          {STATUS_LOOK[s].label}
        </span>
      ))}
    </div>
  );
}

export function Segmented<T extends string | number>({
  label,
  value,
  options,
  onChange,
  size = "sm",
  disabled,
}: {
  label: string;
  value: T;
  options: { value: T; label: string }[];
  onChange: (value: T) => void;
  size?: "sm" | "md";
  disabled?: boolean;
}) {
  return (
    <div
      role="group"
      aria-label={label}
      className={cn("inline-flex max-w-full bg-sand", size === "md" ? "rounded-xl p-1" : "rounded-btn p-[3px]")}
    >
      {options.map((option) => {
        const active = option.value === value;
        return (
          <button
            key={String(option.value)}
            type="button"
            aria-pressed={active}
            disabled={disabled}
            onClick={() => onChange(option.value)}
            className={cn(
              "font-semibold transition-colors outline-none focus-visible:ring-3 focus-visible:ring-ring/40 disabled:opacity-60",
              size === "md" ? "min-h-10 rounded-[9px] px-4 text-sm" : "min-h-9 rounded-lg px-3.5 text-[13px]",
              active ? "bg-surface text-ink shadow-sm" : "text-ink-muted hover:text-ink",
            )}
          >
            {option.label}
          </button>
        );
      })}
    </div>
  );
}

export function Meter({ value, className, barClassName }: { value: number; className?: string; barClassName?: string }) {
  return (
    <span aria-hidden className={cn("block h-1.5 overflow-hidden rounded-full bg-track", className)}>
      <span
        className={cn("block h-full rounded-full transition-[width] duration-500", barClassName ?? "bg-olive")}
        style={{ width: `${Math.max(0, Math.min(100, value))}%` }}
      />
    </span>
  );
}

export function Metric({
  label,
  value,
  hint,
  mono,
  className,
}: {
  label: string;
  value: ReactNode;
  hint?: ReactNode;
  mono?: boolean;
  className?: string;
}) {
  return (
    <div className={cn("min-w-0", className)}>
      <p className="text-xs text-ink-muted">{label}</p>
      <p className={cn("mt-1 text-base font-semibold tabular-nums", mono && "font-mono font-medium")}>{value}</p>
      {hint && <p className="mt-0.5 text-xs text-ink-muted">{hint}</p>}
    </div>
  );
}

export function LoadingBlock({ rows = 3, className }: { rows?: number; className?: string }) {
  return (
    <div className={cn("flex flex-col gap-3", className)} aria-busy="true" aria-label="Loading">
      {Array.from({ length: rows }, (_, i) => (
        <Skeleton key={i} className={cn("h-5 bg-sand", i === 0 && "w-2/3", i === rows - 1 && "w-1/2")} />
      ))}
    </div>
  );
}

export function EmptyState({ title, children, className }: { title: string; children?: ReactNode; className?: string }) {
  return (
    <div className={cn("flex flex-col items-center gap-2 rounded-xl bg-bg px-4 py-8 text-center", className)}>
      <InboxIcon aria-hidden className="size-6 text-ink-muted" />
      <p className="text-sm font-semibold">{title}</p>
      {children && <p className="max-w-sm text-[13px] text-ink-muted">{children}</p>}
    </div>
  );
}

export function ErrorState({ message, onRetry, className }: { message: string; onRetry?: () => void; className?: string }) {
  return (
    <div role="alert" className={cn("flex flex-wrap items-center gap-3 rounded-xl bg-alert-soft px-4 py-3 text-alert-text", className)}>
      <AlertTriangleIcon aria-hidden className="size-4 shrink-0" />
      <p className="min-w-0 flex-1 text-sm">{message}</p>
      {onRetry && (
        <Button variant="outline" size="touch-sm" onClick={onRetry}>
          Try again
        </Button>
      )}
    </div>
  );
}

/** For data the backend can't give yet, or when it's unreachable. Calmer than an error. */
export function NotConnected({
  kind,
  message,
  onRetry,
  className,
}: {
  kind: "offline" | "missing";
  message: string;
  onRetry?: () => void;
  className?: string;
}) {
  return (
    <div role="status" className={cn("flex flex-wrap items-center gap-3 rounded-xl bg-bg px-4 py-3.5", className)}>
      <UnplugIcon aria-hidden className="size-5 shrink-0 text-ink-muted" />
      <div className="min-w-0 flex-1">
        <p className="text-sm font-semibold">{kind === "offline" ? "Can't reach the backend" : "Not connected yet"}</p>
        <p className="text-[13px] text-ink-muted">
          {kind === "offline"
            ? "Start it in app/backend with uv run fastapi dev main.py, or switch to demo mode."
            : message}
        </p>
      </div>
      {onRetry && (
        <Button variant="outline" size="touch-sm" onClick={onRetry}>
          Try again
        </Button>
      )}
    </div>
  );
}

interface ResourceLike<T> {
  data?: T;
  error?: string;
  errorKind?: ErrorKind;
  reload: () => void;
}

/** Loading, error and empty states for one piece of fetched data. */
export function Async<T>({
  res,
  loading,
  isEmpty,
  empty,
  children,
}: {
  res: ResourceLike<T>;
  loading?: ReactNode;
  isEmpty?: (data: T) => boolean;
  empty?: ReactNode;
  children: (data: T) => ReactNode;
}) {
  if (res.data === undefined) {
    if (res.error && (res.errorKind === "offline" || res.errorKind === "missing")) {
      return <NotConnected kind={res.errorKind} message={res.error} onRetry={res.reload} />;
    }
    if (res.error) return <ErrorState message={res.error} onRetry={res.reload} />;
    return <>{loading ?? <LoadingBlock />}</>;
  }
  if (isEmpty?.(res.data)) return <>{empty}</>;
  return <>{children(res.data)}</>;
}
