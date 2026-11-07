"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

import { Logo } from "@/components/art";
import { Dot, LinkPill, Pill } from "@/components/common";
import { useNow } from "@/lib/hooks";
import { droneLink, nodeLink, useLive } from "@/lib/socket";
import { cn } from "@/lib/utils";
import { BatteryRing } from "./battery-ring";
import { ModeSwitch } from "./mode-switch";

export const NAV_LINKS = [
  { href: "/", label: "Dashboard" },
  { href: "/mission", label: "Mission" },
  { href: "/beds", label: "Beds" },
  { href: "/schedule", label: "Schedule" },
  { href: "/history", label: "History" },
] as const;

export function isActive(pathname: string, href: string) {
  return href === "/" ? pathname === "/" : pathname === href || pathname.startsWith(`${href}/`);
}

export function TopNav() {
  const pathname = usePathname();
  const live = useLive();
  const now = useNow();
  const drone = droneLink(live, now);
  const node = nodeLink(live, now);
  const battery = live.telemetry && drone.online ? live.telemetry.battery_pct : null;

  return (
    <header className="sticky top-0 z-30 border-b border-line bg-surface/95 backdrop-blur supports-[backdrop-filter]:bg-surface/85">
      <div className="mx-auto flex max-w-[1360px] flex-wrap items-center gap-x-7 gap-y-3 px-4 py-3 sm:px-7 sm:py-3.5">
        <Link href="/" className="flex items-center gap-2.5 text-ink hover:text-ink">
          <Logo className="size-[30px] sm:size-[34px]" />
          <span className="text-[19px] font-bold tracking-[-0.01em] sm:text-xl">AeroBloom</span>
        </Link>

        <nav aria-label="Main" className="hidden flex-1 flex-wrap gap-1 md:flex">
          {NAV_LINKS.map(({ href, label }) => {
            const active = isActive(pathname, href);
            return (
              <Link
                key={href}
                href={href}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "rounded-lg px-3.5 py-2 text-sm transition-colors",
                  active ? "bg-ok-soft font-semibold text-ink hover:text-ink" : "font-medium text-ink-muted hover:bg-sand/70 hover:text-ink",
                )}
              >
                {label}
              </Link>
            );
          })}
        </nav>

        <div className="ml-auto flex flex-wrap items-center gap-2.5 md:ml-0">
          <ModeSwitch />
          <LinkPill tone={drone.tone} className="hidden md:inline-flex">
            {drone.label}
          </LinkPill>
          <LinkPill tone={node.tone} className="hidden md:inline-flex">
            {node.label}
          </LinkPill>
          <span className="hidden items-center gap-2 text-[13px] text-ink-muted md:inline-flex">
            <BatteryRing pct={battery} />
            <span className="hidden xl:inline">Battery</span>
          </span>
          <Pill tone={drone.tone} className="px-2.5 py-1 text-xs md:hidden">
            <Dot tone={drone.tone} className="size-[7px]" />
            <span className="sr-only">{drone.label}</span>
            <span aria-hidden className={battery !== null ? "font-mono" : undefined}>
              {battery !== null ? `${Math.round(battery)}%` : drone.online ? "Ready" : "Offline"}
            </span>
          </Pill>
        </div>
      </div>
    </header>
  );
}
