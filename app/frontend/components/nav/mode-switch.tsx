"use client";

import { FlaskConicalIcon } from "lucide-react";

import { Segmented } from "@/components/common";
import { Button } from "@/components/ui/button";
import { setMode, useMode, type Mode } from "@/lib/mode";

export function ModeSwitch() {
  const mode = useMode();
  return (
    <Segmented<Mode>
      label="Data source"
      value={mode}
      onChange={setMode}
      options={[
        { value: "live", label: "Live" },
        { value: "demo", label: "Demo" },
      ]}
    />
  );
}

export function DemoBanner() {
  const mode = useMode();
  if (mode !== "demo") return null;
  return (
    <div role="status" className="border-b border-watch/40 bg-watch-soft text-watch-text">
      <div className="mx-auto flex max-w-[1360px] flex-wrap items-center gap-x-4 gap-y-2 px-4 py-2 sm:px-7">
        <FlaskConicalIcon aria-hidden className="size-4 shrink-0" />
        <p className="min-w-0 flex-1 text-sm">
          <span className="font-semibold">Demo mode.</span> Everything on screen is a simulated garden, not live data.
        </p>
        <Button variant="outline" size="touch-sm" className="min-h-9 border-watch/50 bg-surface/70" onClick={() => setMode("live")}>
          Switch to live
        </Button>
      </div>
    </div>
  );
}
