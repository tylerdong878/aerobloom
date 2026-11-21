"use client";

import { useEffect, useState } from "react";

import { ApiError } from "@/lib/errors";

export type Fetched<T> = {
  // undefined until the first answer
  data: T | undefined;
  error: string | null;
};

/**
 * Loads with a generated client call, such as () => gardenListBeds(...), once and again
 * whenever a key changes. Bump a key after a change to refetch. Keeps the previous data
 * while reloading, so the page doesn't flash empty.
 */
export function useFetch<T>(load: () => Promise<{ data: T }>, keys: unknown[]): Fetched<T> {
  const [state, setState] = useState<Fetched<T>>({ data: undefined, error: null });

  useEffect(() => {
    let cancelled = false;
    load().then(
      ({ data }) => !cancelled && setState({ data, error: null }),
      (error: unknown) =>
        !cancelled &&
        setState((current) => ({ ...current, error: messageOf(error) })),
    );
    return () => {
      cancelled = true;
    };
    // The caller lists what load depends on in keys.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, keys);

  return state;
}

export function messageOf(error: unknown) {
  return error instanceof ApiError || error instanceof Error ? error.message : String(error);
}

/** Date.now(), refreshed every minute, for "12 min ago" labels. 0 until mounted. */
export function useNow() {
  const [now, setNow] = useState(0);
  useEffect(() => {
    const update = () => setNow(Date.now());
    const timer = setInterval(update, 60_000);
    const first = setTimeout(update, 0);
    return () => {
      clearInterval(timer);
      clearTimeout(first);
    };
  }, []);
  return now;
}
