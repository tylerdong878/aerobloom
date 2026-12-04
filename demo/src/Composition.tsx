import { useMemo } from "react";
import {
  AbsoluteFill,
  Composition,
  Easing,
  OffthreadVideo,
  Sequence,
  interpolate,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { EVENTS, SOURCE_H, SOURCE_W } from "./events";
import { OUTPUT_DURATION, sourceAt, speedAt, speedupAt } from "./speed";
import {
  buildCamera,
  buildCursor,
  cameraAt,
  cursorAt,
  type CursorState,
} from "./timeline";

const FPS = 60;
const WIDTH = 1920;
const HEIGHT = 1080;

/** Fraction of the canvas height left as padding above and below the window. */
const PAD = 0.075;

export const MyComposition = () => {
  return (
    <Composition
      id="AppDemo"
      component={AppDemo}
      durationInFrames={Math.floor(OUTPUT_DURATION * FPS)}
      fps={FPS}
      width={WIDTH}
      height={HEIGHT}
    />
  );
};

const Background: React.FC = () => (
  <AbsoluteFill
    style={{
      background: [
        "radial-gradient(ellipse 70% 60% at 12% 8%, rgba(132, 204, 22, 0.55), transparent 60%)",
        "radial-gradient(ellipse 60% 70% at 92% 95%, rgba(245, 158, 11, 0.45), transparent 60%)",
        "radial-gradient(ellipse 80% 80% at 80% 10%, rgba(13, 148, 136, 0.55), transparent 65%)",
        "linear-gradient(135deg, #0b3b2e 0%, #14532d 45%, #1f2937 100%)",
      ].join(", "),
    }}
  />
);

export const AppDemo: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  // everything below runs on source time; speedups only change the mapping
  const t = sourceAt(frame / fps);
  const speed = speedAt(t);
  const sourceFrame = Math.round(t * fps);

  const camTracks = useMemo(() => buildCamera(EVENTS), []);
  const curTrack = useMemo(() => buildCursor(EVENTS), []);
  const cam = cameraAt(camTracks, t * fps, fps);
  const cur = cursorAt(curTrack, t);
  // no one is driving while it fast-forwards
  cur.opacity *= interpolate(speed, [1, 1.6], [1, 0], {
    extrapolateRight: "clamp",
  });

  // the window at rest: centred, 16:10, with PAD above and below
  const wh = height * (1 - 2 * PAD);
  const ww = (wh * SOURCE_W) / SOURCE_H;
  const ox = (width - ww) / 2;
  const oy = (height - wh) / 2;
  const k = ww / SOURCE_W; // canvas px per source px at rest

  // focus point in canvas coords: the pan fraction scaled by the travel the
  // zoom allows, so the window never shows more background than at rest
  const s = cam.zoom;
  const cx = width / 2;
  const cy = height / 2;
  const fx = cx + cam.nx * (ww / 2) * (1 - 1 / s);
  const fy = cy + cam.ny * (wh / 2) * (1 - 1 / s);

  // window rect after zoom (laid out at final size so the video stays sharp)
  const left = cx + s * (ox - fx);
  const top = cy + s * (oy - fy);
  const scale = k * s; // canvas px per source px now

  return (
    <AbsoluteFill>
      <Background />
      <div
        style={{
          position: "absolute",
          left,
          top,
          width: ww * s,
          height: wh * s,
          borderRadius: 14 * s,
          overflow: "hidden",
          boxShadow: [
            `0 ${30 * s}px ${80 * s}px rgba(0, 0, 0, 0.55)`,
            `0 ${8 * s}px ${24 * s}px rgba(0, 0, 0, 0.35)`,
          ].join(", "),
          outline: "1px solid rgba(255, 255, 255, 0.1)",
          outlineOffset: -1,
          backgroundColor: "#0a0a0a",
        }}
      >
        {/* offset the video's timeline so it shows source frame `sourceFrame` */}
        <Sequence from={frame - sourceFrame} layout="none">
          <OffthreadVideo
            src={staticFile("app-demo.mp4")}
            muted
            style={{ width: "100%", height: "100%", display: "block" }}
          />
        </Sequence>
      </div>
      <Cursor state={cur} t={t} left={left} top={top} scale={scale} />
      <SpeedBadge
        speed={speed}
        target={speedupAt(t)?.speed ?? 1}
        bottom={oy / 2}
      />
    </AbsoluteFill>
  );
};

/** A small "10×" pill in the padding under the window while fast-forwarding. */
const SpeedBadge: React.FC<{
  speed: number;
  target: number;
  bottom: number;
}> = ({ speed, target, bottom }) => {
  const on =
    target > 1
      ? interpolate(speed, [1, 1 + (target - 1) * 0.6], [0, 1], {
          extrapolateLeft: "clamp",
          extrapolateRight: "clamp",
        })
      : 0;
  if (on <= 0) return null;
  return (
    <AbsoluteFill
      style={{
        justifyContent: "flex-end",
        alignItems: "center",
        pointerEvents: "none",
      }}
    >
      <div
        style={{
          marginBottom: bottom - 19,
          height: 38,
          padding: "0 16px 0 12px",
          display: "flex",
          alignItems: "center",
          gap: 8,
          borderRadius: 19,
          backgroundColor: "rgba(10, 10, 10, 0.55)",
          border: "1px solid rgba(255, 255, 255, 0.14)",
          color: "white",
          fontFamily:
            "-apple-system, BlinkMacSystemFont, 'Inter', 'Segoe UI', sans-serif",
          fontSize: 18,
          fontWeight: 600,
          letterSpacing: 0.2,
          opacity: on,
          translate: `0 ${(1 - on) * 10}px`,
          boxShadow: "0 6px 20px rgba(0, 0, 0, 0.3)",
        }}
      >
        <svg width={20} height={20} viewBox="0 0 24 24" fill="white">
          <path d="M3 5.5v13a1 1 0 0 0 1.6.8L12 14v4.5a1 1 0 0 0 1.6.8l8.7-6.5a1 1 0 0 0 0-1.6L13.6 4.7A1 1 0 0 0 12 5.5V10L4.6 4.7A1 1 0 0 0 3 5.5Z" />
        </svg>
        {target}×
      </div>
    </AbsoluteFill>
  );
};

/** Size of the cursor in source px (a retina macOS cursor is ~44px tall). */
const CURSOR_SIZE = 58;

const Cursor: React.FC<{
  state: CursorState;
  t: number;
  left: number;
  top: number;
  scale: number;
}> = ({ state, t, left, top, scale }) => {
  const px = (x: number) => left + x * scale;
  const py = (y: number) => top + y * scale;
  const size = CURSOR_SIZE * scale;

  return (
    <AbsoluteFill style={{ pointerEvents: "none" }}>
      {state.clicks.map((c) => {
        const u = (t - c.t) / 0.6;
        const r =
          interpolate(u, [0, 1], [8, 64], {
            extrapolateRight: "clamp",
            easing: Easing.out(Easing.cubic),
          }) * scale;
        const o = interpolate(u, [0, 0.15, 1], [0, 0.9, 0], {
          extrapolateRight: "clamp",
        });
        return (
          <div
            key={c.t}
            style={{
              position: "absolute",
              left: px(c.x) - r,
              top: py(c.y) - r,
              width: r * 2,
              height: r * 2,
              borderRadius: "50%",
              border: `${Math.max(1.5, 4 * scale)}px solid rgba(255, 255, 255, ${o})`,
              backgroundColor: `rgba(255, 255, 255, ${o * 0.18})`,
              boxShadow: `0 0 ${12 * scale}px rgba(255, 255, 255, ${o * 0.35})`,
            }}
          />
        );
      })}
      <svg
        width={size}
        height={size}
        viewBox="0 0 32 32"
        style={{
          position: "absolute",
          // hotspot (the tip) sits at (4, 3) in the viewBox
          left: px(state.x) - (4 / 32) * size,
          top: py(state.y) - (3 / 32) * size,
          opacity: state.opacity,
          scale: String(1 - 0.14 * state.pressed),
          transformOrigin: `${(4 / 32) * 100}% ${(3 / 32) * 100}%`,
          overflow: "visible",
          filter: `drop-shadow(0 ${1.5 * scale}px ${3 * scale}px rgba(0,0,0,0.45))`,
        }}
      >
        <path
          d="M4 3 L4 25.5 L9.6 20.4 L13.3 28.6 L17.1 27 L13.5 18.9 L21 18.9 Z"
          fill="#111"
          stroke="#fff"
          strokeWidth={1.8}
          strokeLinejoin="round"
        />
      </svg>
    </AbsoluteFill>
  );
};
