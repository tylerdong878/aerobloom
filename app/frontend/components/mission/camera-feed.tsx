"use client";

import { useState } from "react";

import { CanopyScene } from "@/components/art";
import { VIDEO_URL } from "@/lib/api";
import { useNow } from "@/lib/hooks";
import { droneLink, isMissionActive, useLive } from "@/lib/socket";
import { cn } from "@/lib/utils";

const chip = "rounded-md bg-hud-scrim px-2.5 py-1";

export function CameraFeed({ variant, className }: { variant: "tile" | "full"; className?: string }) {
  const live = useLive();
  const now = useNow();
  const drone = droneLink(live, now);
  const [failedUrl, setFailedUrl] = useState<string | null>(null);

  const t = drone.online ? live.telemetry : null;
  const flying = !!t?.flying;
  const mission = isMissionActive(live.mission) ? live.mission : null;
  const det = flying ? live.detection : null;
  const paused = mission?.status === "paused";
  const full = variant === "full";
  const showVideo = !live.demo && drone.online && failedUrl !== VIDEO_URL;
  const pose = t?.pose_error_cm != null ? `±${Math.round(t.pose_error_cm)} cm` : "pose —";

  return (
    <div
      className={cn(
        "relative isolate overflow-hidden bg-feed font-mono text-hud-ink",
        full ? "min-h-[300px] rounded-card sm:min-h-[520px]" : "h-[200px] rounded-xl",
        className,
      )}
    >
      {showVideo ? (
        // MJPEG streams need a plain img; next/image can't render them.
        // eslint-disable-next-line @next/next/no-img-element
        <img
          src={VIDEO_URL}
          alt="Live drone camera"
          className="absolute inset-0 size-full object-cover"
          onError={() => setFailedUrl(VIDEO_URL)}
        />
      ) : (
        <CanopyScene
          seed={det?.bed_id ?? 3}
          stress={det?.stress ?? 0.25}
          drift={flying && !paused}
          className={cn("transition-opacity", !flying && "opacity-40")}
        />
      )}

      {!flying && (
        <div className="absolute inset-0 flex flex-col items-center justify-center gap-1 text-center">
          <p className={cn("font-sans font-semibold", full ? "text-lg" : "text-sm")}>
            {drone.online ? "Drone docked" : "Camera offline"}
          </p>
          <p className="font-sans text-xs text-hud-muted">
            {drone.online ? "The feed starts when a mission takes off" : "Waiting for the drone link"}
          </p>
        </div>
      )}

      {det && (
        <>
          <span
            className="absolute rounded-md border-2 border-hud transition-[left,top,width,height] duration-500"
            style={{
              left: `${det.bbox.x * 100}%`,
              top: `${det.bbox.y * 100}%`,
              width: `${det.bbox.w * 100}%`,
              height: `${det.bbox.h * 100}%`,
            }}
          />
          <span
            className={cn(
              "absolute -translate-x-1/2 -translate-y-full rounded-full bg-hud font-medium whitespace-nowrap text-ink",
              full ? "px-3.5 py-1 text-[13px]" : "px-2.5 py-0.5 text-xs",
            )}
            style={{ left: `${(det.bbox.x + det.bbox.w / 2) * 100}%`, top: `calc(${det.bbox.y * 100}% - 8px)` }}
          >
            {full ? `Bed ${det.bed_id} · stress ${det.stress.toFixed(2)} · ${det.label}` : `stress ${det.stress.toFixed(2)}`}
          </span>
        </>
      )}

      {flying && full && (
        <span aria-hidden className="absolute top-1/2 left-1/2 size-7 -translate-x-1/2 -translate-y-1/2">
          <span className="absolute top-0 left-[13px] h-7 w-0.5 bg-hud-ink/70" />
          <span className="absolute top-[13px] left-0 h-0.5 w-7 bg-hud-ink/70" />
        </span>
      )}

      {flying && t && (
        <>
          <div
            className={cn(
              "absolute inset-x-0 top-0 flex flex-wrap justify-between gap-2",
              full ? "p-4 text-[13px]" : "p-3 text-[11px]",
            )}
          >
            <span className={full ? chip : undefined}>
              ALT {t.alt_m.toFixed(1)} m{full && ` · SPD ${t.speed_mps.toFixed(1)} m/s`}
            </span>
            {full ? (
              <span className={chip}>
                <span className="text-rec">●</span> REC 720p · {t.fps ?? "—"} fps · {t.latency_ms ?? "—"} ms
              </span>
            ) : (
              <span>SPD {t.speed_mps.toFixed(1)} m/s</span>
            )}
          </div>
          <div
            className={cn(
              "absolute inset-x-0 bottom-0 flex flex-wrap justify-between gap-2",
              full ? "p-4 text-[13px]" : "px-3 pb-2.5 text-[11px]",
            )}
          >
            {full ? (
              <>
                <span className={chip}>
                  pose x {t.x_m.toFixed(2)} y {t.y_m.toFixed(2)} yaw {t.yaw_deg}° · {pose}
                </span>
                {mission?.hover_s != null && (
                  <span className={chip}>
                    hover hold {Math.floor(mission.hover_s)} / {mission.hover_target_s} s
                  </span>
                )}
              </>
            ) : (
              <span>
                {det ? "centered over plant" : mission ? "en route" : "hovering"} · {pose}
              </span>
            )}
          </div>
        </>
      )}

      {paused && (
        <span className="absolute top-1/2 left-1/2 -translate-x-1/2 translate-y-6 rounded-full bg-watch-soft px-3 py-1 font-sans text-xs font-semibold text-watch-text">
          Paused, holding position
        </span>
      )}
    </div>
  );
}
