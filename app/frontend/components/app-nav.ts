import {
  ActivityIcon,
  CalendarClockIcon,
  ChartSplineIcon,
  LayoutDashboardIcon,
  type LucideIcon,
  PlaneIcon,
  Settings2Icon,
  SproutIcon,
} from "lucide-react";

export type NavPage = { title: string; url: string; icon: LucideIcon };

/** The sidebar's pages, in order. */
export const MAIN_PAGES: NavPage[] = [
  { title: "Overview", url: "/", icon: LayoutDashboardIcon },
  { title: "Beds", url: "/beds", icon: SproutIcon },
  { title: "Sensors", url: "/sensors", icon: ChartSplineIcon },
  { title: "Drone", url: "/drone", icon: PlaneIcon },
  { title: "Schedule", url: "/schedule", icon: CalendarClockIcon },
  { title: "Activity", url: "/activity", icon: ActivityIcon },
];

/** Pinned to the bottom of the sidebar. */
export const SECONDARY_PAGES: NavPage[] = [
  { title: "Settings", url: "/settings", icon: Settings2Icon },
];

/** Whether the page at url is the one showing, counting its subpages (/beds/3 is Beds). */
export function isCurrent(url: string, pathname: string) {
  return url === "/" ? pathname === "/" : pathname === url || pathname.startsWith(`${url}/`);
}

/** The title of the page showing, for the header. */
export function currentTitle(pathname: string) {
  return [...MAIN_PAGES, ...SECONDARY_PAGES].find((page) => isCurrent(page.url, pathname))?.title;
}
