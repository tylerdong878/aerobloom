// What the page is showing within its section, such as "Bed 1 · Tomato", for the site
// header's breadcrumb. The page sets it while it's mounted; the header, outside the page,
// reads it.
import { useEffect, useSyncExternalStore } from "react";

let crumb: string | null = null;
const listeners = new Set<() => void>();

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

function set(next: string | null) {
  crumb = next;
  listeners.forEach((listener) => listener());
}

/** The current page's crumb, or null when it has none. */
export function useCrumb() {
  return useSyncExternalStore(
    subscribe,
    () => crumb,
    () => null,
  );
}

/** Show `text` after the section's title while the calling page is mounted. */
export function usePageCrumb(text: string | null) {
  useEffect(() => {
    set(text);
    return () => set(null);
  }, [text]);
}
