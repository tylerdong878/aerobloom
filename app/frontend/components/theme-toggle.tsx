"use client";

import { MoonIcon, SunIcon } from "lucide-react";
import { useTheme } from "next-themes";
import { useSyncExternalStore } from "react";

import { Switch } from "@/components/ui/switch";

const noop = () => () => {};

/** Switches between the light and dark themes. */
export function ThemeToggle() {
  const { resolvedTheme, setTheme } = useTheme();
  // The saved theme is only known in the browser, so render it unchecked on the server.
  const mounted = useSyncExternalStore(noop, () => true, () => false);
  const dark = mounted && resolvedTheme === "dark";

  return (
    <label className="flex items-center gap-1.5 text-muted-foreground">
      <SunIcon className="size-4" />
      <Switch
        checked={dark}
        onCheckedChange={(checked) => setTheme(checked ? "dark" : "light")}
        aria-label="Dark mode"
      />
      <MoonIcon className="size-4" />
    </label>
  );
}
