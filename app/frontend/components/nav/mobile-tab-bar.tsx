"use client";

import { ClockIcon, DropletIcon, LayoutGridIcon } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import { DroneGlyph } from "@/components/art";
import { cn } from "@/lib/utils";
import { isActive } from "./top-nav";

const TABS = [
  { href: "/", label: "Garden", icon: LayoutGridIcon, also: ["/beds"] },
  { href: "/mission", label: "Mission", icon: null, also: [] },
  { href: "/schedule", label: "Water", icon: DropletIcon, also: [] },
  { href: "/history", label: "History", icon: ClockIcon, also: [] },
];

export function MobileTabBar() {
  const pathname = usePathname();
  return (
    <nav
      aria-label="Main"
      className="fixed inset-x-0 bottom-0 z-30 grid grid-cols-4 border-t border-line bg-surface px-2 pt-2 pb-[max(env(safe-area-inset-bottom),12px)] md:hidden"
    >
      {TABS.map(({ href, label, icon: Icon, also }) => {
        const active = isActive(pathname, href) || also.some((p) => isActive(pathname, p));
        return (
          <Link
            key={href}
            href={href}
            aria-current={active ? "page" : undefined}
            className={cn(
              "flex min-h-12 flex-col items-center justify-center gap-1 rounded-lg text-[11px]",
              active ? "font-bold text-ink hover:text-ink" : "font-medium text-ink-muted hover:text-ink",
            )}
          >
            {Icon ? (
              <Icon aria-hidden className="size-[22px]" strokeWidth={active ? 2 : 1.8} />
            ) : (
              <DroneGlyph className={cn("size-[22px]", active ? "stroke-ink" : "stroke-ink-muted")} />
            )}
            {label}
          </Link>
        );
      })}
    </nav>
  );
}
