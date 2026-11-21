"use client";

import { usePathname, useRouter } from "next/navigation";
import { Fragment, useEffect, useRef } from "react";

import { useSession } from "./session-provider";

/**
 * The page, started afresh for each garden: switching gardens remounts it, so nothing the
 * last garden loaded (its beds, readings, a half-edited schedule) shows under the new one.
 * A bed's page goes back to Beds, since that bed belongs to the other garden.
 */
export function GardenScope({ children }: { children: React.ReactNode }) {
  const { garden } = useSession();
  const router = useRouter();
  const pathname = usePathname();
  const shownFor = useRef(garden.id);

  useEffect(() => {
    if (garden.id === shownFor.current) return;
    shownFor.current = garden.id;
    if (pathname.startsWith("/beds/")) router.replace("/beds");
  }, [garden.id, pathname, router]);

  return <Fragment key={garden.id}>{children}</Fragment>;
}
