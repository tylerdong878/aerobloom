"use client";

import { CameraIcon } from "lucide-react";
import Link from "next/link";
import { type RefObject, useRef, useState } from "react";

import { CanopyScene } from "@/components/art";
import { Async, EmptyState, Metric, Panel } from "@/components/common";
import { ConfirmAction } from "@/components/confirm-action";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { Spinner } from "@/components/ui/spinner";
import { api } from "@/lib/api";
import { fmtShortStamp } from "@/lib/format";
import { useMode } from "@/lib/mode";
import { shrinkPhoto } from "@/lib/photos";
import { bedStatus, STATUS_LOOK } from "@/lib/status";
import type { BedSnapshot, InspectedPlant, Inspection, ModelStatus } from "@/lib/types";
import { cn } from "@/lib/utils";

type Res<T> = { data?: T; error?: string; reload: () => void };

const stressStatus = (stress: number) => bedStatus({ moisture_pct: null, stress, threshold_pct: 0 })!;

/** What a photo's stress means; the colours match the bed statuses. */
const VERDICT = { healthy: "Looks healthy", watch: "Some discolouring", needs_water: "Stressed" } as const;

const plural = (count: number, word: string) => `${count} ${word}${count === 1 ? "" : "s"}`;

const toPath = (outline: InspectedPlant["outline"]) =>
  outline.map((polygon) => `M${polygon.map(([x, y]) => `${x} ${y}`).join("L")}Z`).join("");

/** Roughly the middle of a plant's biggest piece, for its number label. */
function labelPoint(outline: InspectedPlant["outline"]): [number, number] {
  const biggest = outline.reduce((a, b) => (b.length > a.length ? b : a), outline[0] ?? []);
  const sum = biggest.reduce(([sx, sy], [x, y]) => [sx + x, sy + y], [0, 0]);
  return [sum[0] / Math.max(1, biggest.length), sum[1] / Math.max(1, biggest.length)];
}

/**
 * A photo with SAM 3's plant outlines drawn over it, coloured by each plant's stress.
 * The SVG is cropped the same way as the image ("cover" or "contain"), so they line up.
 */
export function InspectionImage({
  shot,
  alt,
  fit = "cover",
  numbered = false,
}: {
  shot: Inspection;
  alt: string;
  fit?: "cover" | "contain";
  numbered?: boolean;
}) {
  if (!shot.image_url) return <CanopyScene seed={shot.id} stress={shot.stress} />;
  const { width, height, plants } = shot;
  return (
    <div className="relative size-full">
      {/* Inspection photos come from the backend, outside next/image's configured hosts. */}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img
        src={shot.image_url}
        alt={alt}
        className={cn("size-full", fit === "cover" ? "object-cover" : "object-contain")}
      />
      {width && height && plants.length > 0 && (
        <svg
          viewBox={`0 0 ${width} ${height}`}
          preserveAspectRatio={fit === "cover" ? "xMidYMid slice" : "xMidYMid meet"}
          className="pointer-events-none absolute inset-0 size-full"
          aria-hidden
        >
          {plants.map((plant, i) => {
            const color = STATUS_LOOK[stressStatus(plant.stress)].color;
            const d = toPath(plant.outline);
            return (
              <g key={i}>
                <path d={d} fill="none" stroke="rgb(0 0 0 / 0.45)" strokeWidth={4} vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
                <path d={d} style={{ fill: color, stroke: color }} fillOpacity={0.18} strokeWidth={2} vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
              </g>
            );
          })}
          {numbered &&
            plants.map((plant, i) => {
              const [x, y] = labelPoint(plant.outline);
              const r = Math.max(width, height) / 45;
              return (
                <g key={`label-${i}`} transform={`translate(${x} ${y})`}>
                  <circle r={r} fill="rgb(20 24 18 / 0.78)" />
                  <text
                    textAnchor="middle"
                    dominantBaseline="central"
                    fontSize={r * 1.15}
                    fontWeight={600}
                    fill="white"
                    className="font-sans"
                  >
                    {i + 1}
                  </text>
                </g>
              );
            })}
        </svg>
      )}
    </div>
  );
}

type Upload = { name: string; startedAt: number; model: ModelStatus | null };

/** The bed's latest inspections, with a button to analyse a new photo of it. */
export function PhotoGrid({
  bed,
  res,
  now,
  onChanged,
}: {
  bed: BedSnapshot;
  res: Res<Inspection[]>;
  now: number;
  onChanged: () => void;
}) {
  const demo = useMode() === "demo";
  const input = useRef<HTMLInputElement>(null);
  const [upload, setUpload] = useState<Upload | null>(null);
  const [notice, setNotice] = useState<{ tone: "ok" | "error"; text: string } | null>(null);
  const [shown, setShown] = useState<Inspection | null>(null);
  const [open, setOpen] = useState(false);
  const title = useRef<HTMLHeadingElement>(null);

  async function analyse(file: File) {
    setNotice(null);
    setUpload({ name: file.name, startedAt: Date.now(), model: null });
    api.getModelStatus().then(
      (model) => setUpload((current) => (current ? { ...current, model } : current)),
      () => {},
    );
    try {
      const shot = await api.uploadInspection(bed.id, await shrinkPhoto(file), file.name);
      setNotice({
        tone: "ok",
        text: `Found ${plural(shot.plant_count ?? shot.plants.length, "plant")} in ${file.name}, stress ${shot.stress.toFixed(2)}.`,
      });
      onChanged();
    } catch (e) {
      setNotice({ tone: "error", text: e instanceof Error ? e.message : String(e) });
    } finally {
      setUpload(null);
    }
  }

  return (
    <Panel
      title="Inspection photos"
      action={
        <div className="flex items-center gap-4">
          <Link href="/history?type=inspect" className="text-sm font-semibold">
            All inspections
          </Link>
          <input
            ref={input}
            type="file"
            accept="image/*"
            className="hidden"
            onChange={(e) => {
              const file = e.target.files?.[0];
              e.target.value = "";
              if (file) void analyse(file);
            }}
          />
          <Button
            variant="outline"
            size="touch-sm"
            disabled={demo || upload !== null}
            title={demo ? "Switch to Live to analyse your own photos" : undefined}
            onClick={() => input.current?.click()}
          >
            {upload ? <Spinner /> : <CameraIcon aria-hidden />}
            {upload ? "Analysing…" : "Add photo"}
          </Button>
        </div>
      }
    >
      {upload && <UploadProgress upload={upload} now={now} />}
      {notice && !upload && (
        <p
          role={notice.tone === "error" ? "alert" : "status"}
          className={cn(
            "mb-4 rounded-lg px-3 py-2 text-sm",
            notice.tone === "error" ? "bg-alert-soft text-alert-text" : "bg-ok-soft text-ok-text",
          )}
        >
          {notice.text}
        </p>
      )}
      <Async
        res={res}
        loading={
          <div className="grid grid-cols-[repeat(auto-fill,minmax(200px,1fr))] gap-3.5">
            {Array.from({ length: 4 }, (_, i) => (
              <Skeleton key={i} className="h-[150px] rounded-btn bg-sand" />
            ))}
          </div>
        }
        isEmpty={(list) => list.length === 0}
        empty={
          <EmptyState title="No inspections yet">
            {demo
              ? "Photos appear here after the drone visits this bed."
              : "Photos appear here after a drone mission is imported, or add one from your phone. SAM 3 outlines each plant and scores its stress."}
          </EmptyState>
        }
      >
        {(list) => (
          <div className="grid grid-cols-2 gap-3.5 sm:grid-cols-[repeat(auto-fill,minmax(200px,1fr))]">
            {list.map((shot) => (
              <button
                key={shot.id}
                type="button"
                className="group rounded-btn text-left outline-none focus-visible:ring-3 focus-visible:ring-ring/40"
                onClick={() => {
                  setShown(shot);
                  setOpen(true);
                }}
              >
                <div className="relative h-[120px] overflow-hidden rounded-btn bg-feed transition-opacity group-hover:opacity-90 sm:h-[150px]">
                  <InspectionImage shot={shot} alt={`Bed ${bed.id} inspection, ${fmtShortStamp(shot.ts, now)}`} />
                  <span className="absolute top-2 left-2 rounded-full bg-hud-scrim px-2 py-0.5 font-mono text-[11px] text-hud-ink">
                    stress {shot.stress.toFixed(2)}
                  </span>
                </div>
                <span className="mt-2 block text-[13px] text-ink-muted">
                  {now ? fmtShortStamp(shot.ts, now) : ""}
                  {shot.plant_count !== null && ` · ${plural(shot.plant_count, "plant")}`}
                </span>
              </button>
            ))}
          </div>
        )}
      </Async>

      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent
          initialFocus={title}
          className="max-h-[calc(100dvh-2rem)] gap-4 overflow-y-auto p-4 sm:max-w-3xl sm:p-5"
        >
          {shown && (
            <InspectionDetail
              titleRef={title}
              shot={shown}
              bed={bed}
              now={now}
              onDeleted={() => {
                setOpen(false);
                setNotice(null);
                onChanged();
              }}
            />
          )}
        </DialogContent>
      </Dialog>
    </Panel>
  );
}

function UploadProgress({ upload, now }: { upload: Upload; now: number }) {
  const seconds = Math.max(0, Math.round((now - upload.startedAt) / 1000));
  const { model } = upload;
  const wait =
    model && !model.downloaded
      ? "The first photo downloads SAM 3 (about 3.5 GB) before it can start. This takes a few minutes."
      : model && !model.loaded
        ? "The first photo after a backend restart loads SAM 3 into memory first."
        : null;
  return (
    <div role="status" className="mb-4 flex items-start gap-3 rounded-lg bg-water-soft px-3 py-2.5 text-sm text-water-text">
      <Spinner className="mt-0.5 shrink-0" />
      <div className="min-w-0">
        <p>
          Finding the plants in <span className="font-medium break-all">{upload.name}</span>…{" "}
          <span className="font-mono">{seconds} s</span>
        </p>
        {wait && <p className="mt-0.5 text-[13px]">{wait}</p>}
        {model?.device === "cpu" && (
          <p className="mt-0.5 text-[13px]">The backend has no GPU, so SAM 3 runs on the CPU and is slower.</p>
        )}
      </div>
    </div>
  );
}

function InspectionDetail({
  titleRef,
  shot,
  bed,
  now,
  onDeleted,
}: {
  titleRef: RefObject<HTMLHeadingElement | null>;
  shot: Inspection;
  bed: BedSnapshot;
  now: number;
  onDeleted: () => void;
}) {
  const status = stressStatus(shot.stress);
  const plants = shot.plants.map((plant, i) => ({ ...plant, n: i + 1 }));
  return (
    <>
      <DialogHeader className="pr-8">
        <DialogTitle ref={titleRef} tabIndex={-1} className="text-lg font-bold outline-none">
          {bed.crop}, Bed {bed.id}
        </DialogTitle>
        <DialogDescription className="text-sm text-ink-muted">
          {now ? fmtShortStamp(shot.ts, now) : ""}
          {shot.source && (
            <>
              {" · "}
              <span className="font-mono break-all">{shot.source}</span>
            </>
          )}
          {shot.mission_id !== null && ` · mission ${shot.mission_id}`}
        </DialogDescription>
      </DialogHeader>

      <div
        className={cn(
          "max-h-[min(55dvh,520px)] w-full overflow-hidden rounded-btn bg-feed",
          !(shot.image_url && shot.width && shot.height) && "h-[min(40dvh,320px)]",
        )}
        style={shot.image_url && shot.width && shot.height ? { aspectRatio: `${shot.width} / ${shot.height}` } : undefined}
      >
        <InspectionImage shot={shot} alt={`Bed ${bed.id} inspection photo`} fit="contain" numbered />
      </div>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
        <Metric
          label="Stress"
          value={<span className={STATUS_LOOK[status].text}>{shot.stress.toFixed(2)}</span>}
          hint="0 is healthy, 1 is severe"
        />
        <Metric
          label="Plants found"
          value={shot.plant_count ?? "—"}
          hint={shot.plant_count === null ? "Simulated inspection" : "Outlined by SAM 3"}
        />
        <div className="col-span-2 flex items-center sm:col-span-1">
          <span className={cn("rounded-full px-3 py-1.5 text-[13px] font-semibold", STATUS_LOOK[status].pill)}>
            {VERDICT[status]}
          </span>
        </div>
      </div>

      {plants.length > 0 && (
        <ul className="flex flex-wrap gap-2" aria-label="Stress per plant">
          {plants.map((plant) => (
            <li
              key={plant.n}
              className="flex items-center gap-1.5 rounded-full border border-line px-2.5 py-1 text-[13px]"
            >
              <span className={cn("size-2 rounded-full", STATUS_LOOK[stressStatus(plant.stress)].dot)} aria-hidden />
              Plant {plant.n}
              <span className="font-mono text-ink-muted">{plant.stress.toFixed(2)}</span>
            </li>
          ))}
        </ul>
      )}

      <p className="text-xs text-ink-muted">
        Stress is the share of each plant that has turned yellow or brown instead of green, so it
        catches discoloured leaves but not wilting.
      </p>

      <div className="-mx-4 -mb-4 flex justify-start border-t border-line bg-bg px-4 py-3 sm:-mx-5 sm:-mb-5 sm:px-5">
        <ConfirmAction
          variant="ghost"
          confirmVariant="danger"
          size="touch-sm"
          className="text-alert-text hover:text-alert-text"
          title="Delete this inspection?"
          description="Removes the photo and its stress score from this bed. The History entry stays."
          confirmLabel="Delete inspection"
          pendingLabel="Deleting…"
          onConfirm={async () => {
            await api.deleteInspection(shot.id);
            onDeleted();
          }}
        >
          Delete inspection
        </ConfirmAction>
      </div>
    </>
  );
}
