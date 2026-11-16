"use client";

import { CameraIcon, CameraOffIcon } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { processingAnalyseUploadedFrame, type FrameResult } from "@/lib/client";

const FRAME_INTERVAL_MS = 500;
const JPEG_QUALITY = 0.8;
const CAMERA_CONSTRAINTS: MediaStreamConstraints = {
  video: {
    facingMode: "environment",
    width: { ideal: 1280 },
    height: { ideal: 720 },
  },
  audio: false,
};
const OUTLINE_COLOUR = "#22c55e";
const OUTLINE_FILL = "rgb(34 197 94 / 0.3)"; // OUTLINE_COLOUR, see-through
const DEFAULT_PROMPT = "plant";

export function CameraView() {
  const videoRef = useRef<HTMLVideoElement>(null);
  const overlayRef = useRef<HTMLCanvasElement>(null);
  const [prompt, setPrompt] = useState(DEFAULT_PROMPT);
  // The capture loop reads the prompt from here, so edits apply from the next frame
  // without restarting the camera.
  const promptRef = useRef(prompt);
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<FrameResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  // While running: open the camera, then send a frame, wait for its result, and repeat.
  // Waiting for each result means slow analysis never piles up requests.
  useEffect(() => {
    if (!running) return;
    const video = videoRef.current!;
    const snapshot = document.createElement("canvas");
    let stream: MediaStream | null = null;
    let cancelled = false;

    async function loop() {
      if (!navigator.mediaDevices) {
        throw new Error(
          "Camera needs a secure page. Open this site over HTTPS (pnpm dev:phone).",
        );
      }
      const opened =
        await navigator.mediaDevices.getUserMedia(CAMERA_CONSTRAINTS);
      if (cancelled) return stopTracks(opened);
      stream = opened;
      video.srcObject = stream;
      await video.play();

      while (!cancelled) {
        const started = performance.now();
        const frame = await captureFrame(video, snapshot);
        if (frame) {
          try {
            const { data: analysed, error } =
              await processingAnalyseUploadedFrame({
                body: {
                  image: frame,
                  prompt: promptRef.current.trim() || DEFAULT_PROMPT,
                },
              });
            if (error) {
              throw new Error("Analysis failed. Is the backend running?");
            }
            if (cancelled) break;
            setResult(analysed);
            setError(null);
          } catch (analysisError) {
            if (!cancelled) setError(messageOf(analysisError));
          }
        }
        await sleep(FRAME_INTERVAL_MS - (performance.now() - started));
      }
    }

    loop().catch((cameraError) => {
      if (cancelled) return;
      setError(messageOf(cameraError));
      setRunning(false);
    });

    return () => {
      cancelled = true;
      if (stream) stopTracks(stream);
      video.srcObject = null;
    };
  }, [running]);

  useEffect(() => {
    drawOverlay(overlayRef.current!, videoRef.current!, result);
  }, [result]);

  function toggle() {
    setResult(null);
    setError(null);
    setRunning(!running);
  }

  function changePrompt(value: string) {
    setPrompt(value);
    promptRef.current = value;
  }

  return (
    <div className="flex flex-col gap-3">
      <div className="relative min-h-48 overflow-hidden rounded-lg bg-muted">
        <video
          ref={videoRef}
          className="block h-auto w-full"
          autoPlay
          muted
          playsInline
        />
        <canvas
          ref={overlayRef}
          className="pointer-events-none absolute inset-0 h-full w-full"
        />
      </div>

      <div className="flex flex-col gap-1.5">
        <Label htmlFor="prompt">Look for</Label>
        <Input
          id="prompt"
          value={prompt}
          onChange={(event) => changePrompt(event.target.value)}
          placeholder={DEFAULT_PROMPT}
          maxLength={100}
        />
      </div>

      <Button size="lg" onClick={toggle}>
        {running ? <CameraOffIcon /> : <CameraIcon />}
        {running ? "Stop camera" : "Start camera"}
      </Button>

      {error && (
        <Alert variant="destructive">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}
      {running && result && (
        <p className="text-sm text-muted-foreground">{describe(result)}</p>
      )}
    </div>
  );
}

function describe(result: FrameResult) {
  const count = result.plants.length;
  if (count === 0) return "No plants in view.";
  return `${count} ${count === 1 ? "plant" : "plants"}`;
}

/** The current video frame as a JPEG, or null before the camera has delivered one. */
function captureFrame(
  video: HTMLVideoElement,
  canvas: HTMLCanvasElement,
): Promise<Blob | null> {
  if (video.videoWidth === 0) return Promise.resolve(null);
  canvas.width = video.videoWidth;
  canvas.height = video.videoHeight;
  canvas.getContext("2d")!.drawImage(video, 0, 0);
  return new Promise((resolve) =>
    canvas.toBlob(resolve, "image/jpeg", JPEG_QUALITY),
  );
}

/** Outline each plant over the video, scaling from frame pixels to the displayed size. */
function drawOverlay(
  canvas: HTMLCanvasElement,
  video: HTMLVideoElement,
  result: FrameResult | null,
) {
  const ratio = window.devicePixelRatio;
  canvas.width = canvas.clientWidth * ratio;
  canvas.height = canvas.clientHeight * ratio;
  const context = canvas.getContext("2d")!;
  context.clearRect(0, 0, canvas.width, canvas.height);
  if (!result || video.videoWidth === 0) return;

  const scale = canvas.width / video.videoWidth;
  context.lineWidth = 2 * ratio;
  context.font = `${14 * ratio}px sans-serif`;
  context.strokeStyle = OUTLINE_COLOUR;
  for (const plant of result.plants) {
    const shape = outlinePath(plant.outline, scale);
    context.fillStyle = OUTLINE_FILL;
    context.fill(shape);
    context.stroke(shape);

    const { x, y } = plant.bbox;
    context.fillStyle = OUTLINE_COLOUR;
    context.fillText(
      `${Math.round(plant.confidence * 100)}%`,
      x * scale,
      y * scale - 6 * ratio,
    );
  }
}

/** One path holding every polygon of a plant's outline, scaled to the canvas. */
function outlinePath(outline: [number, number][][], scale: number) {
  const path = new Path2D();
  for (const polygon of outline) {
    polygon.forEach(([x, y], index) => {
      if (index === 0) path.moveTo(x * scale, y * scale);
      else path.lineTo(x * scale, y * scale);
    });
    path.closePath();
  }
  return path;
}

function stopTracks(stream: MediaStream) {
  stream.getTracks().forEach((track) => track.stop());
}

function sleep(ms: number) {
  return new Promise((resolve) => setTimeout(resolve, Math.max(0, ms)));
}

function messageOf(error: unknown) {
  return error instanceof Error ? error.message : String(error);
}
