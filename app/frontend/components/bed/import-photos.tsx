"use client";

import { CheckIcon, FolderOpenIcon, ImagesIcon } from "lucide-react";
import { useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Spinner } from "@/components/ui/spinner";
import { api } from "@/lib/api";
import { ApiError } from "@/lib/errors";
import { fmtShortStamp } from "@/lib/format";
import { useNow } from "@/lib/hooks";
import { useMode } from "@/lib/mode";
import { flightTime, isPhoto, shrinkPhoto, waypointOf } from "@/lib/photos";
import type { BedSnapshot } from "@/lib/types";
import { cn } from "@/lib/utils";

type RowState = "waiting" | "working" | "done" | "failed" | "skipped";

interface Row {
  path: string;
  file: File;
  bed: BedSnapshot | null;
  takenAt: Date | null;
  state: RowState;
  message?: string;
}

const plural = (count: number, word: string) => `${count} ${word}${count === 1 ? "" : "s"}`;

/**
 * Imports a drone mission's photos. The navigator saves them as
 * maps/<map>/inspections/<YYYYMMDD-HHMMSS>/<waypoint>.jpg, so each photo goes to the bed
 * with that waypoint and takes its time from the folder name.
 */
export function ImportPhotos({ beds, onDone }: { beds: BedSnapshot[]; onDone: () => void }) {
  const demo = useMode() === "demo";
  const now = useNow();
  const [open, setOpen] = useState(false);
  const [rows, setRows] = useState<Row[]>([]);
  const [running, setRunning] = useState(false);
  const [stopped, setStopped] = useState<string | null>(null);
  const [progress, setProgress] = useState({ at: 0, of: 0 });
  const folderInput = useRef<HTMLInputElement>(null);
  const filesInput = useRef<HTMLInputElement>(null);

  const withWaypoint = beds.filter((b) => b.waypoint);
  const todo = rows.filter((r) => r.state === "waiting" || r.state === "failed");
  const done = rows.filter((r) => r.state === "done").length;
  const matched = rows.filter((r) => r.bed).length;

  function choose(list: FileList | null) {
    const byWaypoint = new Map(withWaypoint.map((b) => [b.waypoint!.toLowerCase(), b]));
    const next = Array.from(list ?? [])
      .filter(isPhoto)
      .map((file): Row => {
        const path = file.webkitRelativePath || file.name;
        const bed = byWaypoint.get(waypointOf(file.name).toLowerCase()) ?? null;
        return { path, file, bed, takenAt: flightTime(path), state: bed ? "waiting" : "skipped" };
      })
      .sort((a, b) => a.path.localeCompare(b.path));
    setRows(next);
    setStopped(null);
  }

  const update = (path: string, patch: Partial<Row>) =>
    setRows((prev) => prev.map((r) => (r.path === path ? { ...r, ...patch } : r)));

  async function run() {
    setRunning(true);
    setStopped(null);
    let added = 0;
    for (const [i, row] of todo.entries()) {
      setProgress({ at: i + 1, of: todo.length });
      update(row.path, { state: "working", message: undefined });
      try {
        const shot = await api.uploadInspection(row.bed!.id, await shrinkPhoto(row.file), row.file.name, row.takenAt ?? undefined);
        added++;
        update(row.path, {
          state: "done",
          message: `${plural(shot.plant_count ?? shot.plants.length, "plant")}, stress ${shot.stress.toFixed(2)}`,
        });
      } catch (e) {
        const message = e instanceof Error ? e.message : String(e);
        update(row.path, { state: "failed", message });
        // Every other photo would fail the same way, so stop and say why once.
        if (e instanceof ApiError && (e.kind === "offline" || e.status === 503)) {
          update(row.path, { state: "waiting", message: undefined });
          setStopped(message);
          break;
        }
      }
    }
    setRunning(false);
    if (added) onDone();
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (running) return;
        setOpen(next);
        if (next) {
          setRows([]);
          setStopped(null);
        }
      }}
    >
      <DialogTrigger
        render={<Button variant="outline" size="touch" disabled={demo} title={demo ? "Switch to Live to import real photos" : undefined} />}
      >
        <ImagesIcon aria-hidden />
        Import photos
      </DialogTrigger>
      <DialogContent className="max-h-[calc(100dvh-2rem)] gap-5 overflow-y-auto p-5 sm:max-w-xl">
        <DialogHeader>
          <DialogTitle className="text-lg font-bold">Import flight photos</DialogTitle>
          <DialogDescription className="text-sm text-ink-muted">
            Pick a mission folder from <span className="font-mono">maps/&lt;map&gt;/inspections/</span> on the
            drone laptop. Each photo is named after the waypoint it was taken at, so it goes to the bed with
            that waypoint. SAM 3 then outlines the plants and scores their stress.
          </DialogDescription>
        </DialogHeader>

        <input
          ref={folderInput}
          type="file"
          multiple
          className="hidden"
          // Not in React's types yet, but every desktop browser supports picking a folder.
          {...{ webkitdirectory: "" }}
          onChange={(e) => {
            choose(e.target.files);
            e.target.value = "";
          }}
        />
        <input
          ref={filesInput}
          type="file"
          accept="image/*"
          multiple
          className="hidden"
          onChange={(e) => {
            choose(e.target.files);
            e.target.value = "";
          }}
        />

        {withWaypoint.length === 0 && (
          <p className="rounded-lg bg-watch-soft px-3 py-2 text-sm text-watch-text">
            None of your beds has a drone waypoint yet, so no photo can be matched. Edit a bed and enter the
            waypoint you saved next to it, such as <span className="font-mono">bed_1</span>.
          </p>
        )}

        {rows.length === 0 ? (
          <div className="grid gap-2.5 sm:grid-cols-2">
            <Button variant="outline" size="touch" onClick={() => folderInput.current?.click()}>
              <FolderOpenIcon aria-hidden />
              Choose a folder
            </Button>
            <Button variant="outline" size="touch" onClick={() => filesInput.current?.click()}>
              <ImagesIcon aria-hidden />
              Choose photos
            </Button>
          </div>
        ) : (
          <div className="flex flex-col gap-2">
            <div className="flex items-baseline justify-between gap-3 text-sm">
              <span className="text-ink-muted">
                {plural(rows.length, "photo")}, {matched} {matched === 1 ? "matches a bed" : "match a bed"}
              </span>
              {!running && (
                <button type="button" className="font-semibold text-olive" onClick={() => setRows([])}>
                  Choose others
                </button>
              )}
            </div>
            <ul className="max-h-[40dvh] divide-y divide-line overflow-y-auto rounded-btn border border-line">
              {rows.map((row) => (
                <li key={row.path} className="flex items-start justify-between gap-3 px-3 py-2.5">
                  <div className="min-w-0">
                    <p className="truncate font-mono text-[13px]" title={row.path}>
                      {row.path}
                    </p>
                    <p className={cn("text-[13px]", row.bed ? "text-ink" : "text-ink-muted")}>
                      {row.bed ? `Bed ${row.bed.id}, ${row.bed.crop}` : `No bed has waypoint ${waypointOf(row.file.name)}`}
                      {row.takenAt && now ? (
                        <span className="text-ink-muted"> · flown {fmtShortStamp(row.takenAt.toISOString(), now)}</span>
                      ) : null}
                    </p>
                    {row.message && (
                      <p className={cn("mt-0.5 text-[13px]", row.state === "failed" ? "text-alert-text" : "text-ok-text")}>
                        {row.message}
                      </p>
                    )}
                  </div>
                  <RowBadge state={row.state} />
                </li>
              ))}
            </ul>
          </div>
        )}

        {stopped && (
          <p role="alert" className="rounded-lg bg-alert-soft px-3 py-2 text-sm text-alert-text">
            Stopped: {stopped}
          </p>
        )}

        <DialogFooter className="-mx-5 -mb-5 bg-bg p-4">
          <Button variant="outline" size="touch" disabled={running} onClick={() => setOpen(false)}>
            {done ? "Close" : "Cancel"}
          </Button>
          {(todo.length > 0 || running) && (
            <Button size="touch" disabled={running} onClick={() => void run()}>
              {running ? (
                <>
                  <Spinner />
                  Analysing {progress.at} of {progress.of}…
                </>
              ) : rows.some((r) => r.state === "failed") || stopped ? (
                `Retry ${plural(todo.length, "photo")}`
              ) : (
                `Analyse ${plural(todo.length, "photo")}`
              )}
            </Button>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function RowBadge({ state }: { state: RowState }) {
  if (state === "working") return <Spinner className="mt-0.5 shrink-0 text-water-text" />;
  if (state === "done") return <CheckIcon className="mt-0.5 size-4 shrink-0 text-ok-text" aria-label="Done" />;
  const label = { waiting: "Waiting", failed: "Failed", skipped: "Skipped" }[state];
  return (
    <span className={cn("shrink-0 text-xs", state === "failed" ? "font-semibold text-alert-text" : "text-ink-muted")}>
      {label}
    </span>
  );
}
