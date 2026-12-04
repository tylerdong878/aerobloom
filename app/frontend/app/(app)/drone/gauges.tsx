"use client";

import type { CSSProperties, ReactNode } from "react";

import { HOT_C, heading, WARM_C } from "@/app/dashboard/drone-camera";
import { cn } from "@/lib/utils";

// Cockpit instruments, all drawn in a -100..100 box. The faces stay dark in both themes,
// like the real thing. Angles are clock angles: 0 at twelve o'clock, going clockwise.
type Tone = "emerald" | "amber" | "red";

const STROKE: Record<Tone, string> = {
  emerald: "stroke-emerald-500",
  amber: "stroke-amber-500",
  red: "stroke-red-500",
};

interface Band {
  from: number;
  to: number;
  tone: Tone;
}

function clamp(value: number, min: number, max: number) {
  return Math.min(max, Math.max(min, value));
}

function at(angle: number, radius: number) {
  const radians = (angle * Math.PI) / 180;
  return [radius * Math.sin(radians), -radius * Math.cos(radians)] as const;
}

function arc(from: number, to: number, radius: number) {
  const [x1, y1] = at(from, radius);
  const [x2, y2] = at(to, radius);
  const large = Math.abs(to - from) > 180 ? 1 : 0;
  return `M ${x1.toFixed(2)} ${y1.toFixed(2)} A ${radius} ${radius} 0 ${large} ${to > from ? 1 : 0} ${x2.toFixed(2)} ${y2.toFixed(2)}`;
}

function steps(from: number, to: number, step: number) {
  return Array.from({ length: Math.round((to - from) / step) + 1 }, (_, index) => from + index * step);
}

// CSS rather than the transform attribute, so the change animates
function spin(angle: number): CSSProperties {
  return { transform: `rotate(${angle}deg)` };
}

/** The square case with four screws, and the round window the face sits in. */
function Housing({ label, children }: { label: string; children: ReactNode }) {
  return (
    <svg viewBox="-100 -100 200 200" className="aspect-square w-full max-w-32" role="img" aria-label={label}>
      <rect x="-98" y="-98" width="196" height="196" rx="24" className="fill-neutral-800 stroke-neutral-950" strokeWidth="2" />
      {[
        [-80, -80],
        [80, -80],
        [-80, 80],
        [80, 80],
      ].map(([x, y]) => (
        <g key={`${x} ${y}`} transform={`translate(${x} ${y}) rotate(${x * y > 0 ? 45 : -45})`}>
          <circle r="6" className="fill-neutral-600" />
          <line x1="-4" x2="4" className="stroke-neutral-900" strokeWidth="2" />
        </g>
      ))}
      <circle r="92" className="fill-neutral-700" />
      <circle r="86" className="fill-neutral-950" />
      {children}
      <path d={arc(-70, -20, 81)} className="fill-none stroke-white/[0.07]" strokeWidth="6" strokeLinecap="round" />
    </svg>
  );
}

function Needle({ angle, off }: { angle: number; off: boolean }) {
  return (
    <>
      <g style={spin(angle)} className={cn("transition-transform duration-500", off && "opacity-25")}>
        <path d="M -3.5 16 L -2 -64 L 0 -78 L 2 -64 L 3.5 16 Z" className="fill-neutral-50" />
        <path d="M -2 -62 L 0 -78 L 2 -62 Z" className="fill-orange-500" />
      </g>
      <circle r="9" className="fill-neutral-800 stroke-neutral-500" strokeWidth="2" />
    </>
  );
}

/** A small LCD window with the exact number. */
function Readout({ y, text }: { y: number; text: string }) {
  return (
    <g>
      <rect x="-26" y={y - 12} width="52" height="24" rx="4" className="fill-black stroke-neutral-700" strokeWidth="1.5" />
      <text y={y} textAnchor="middle" dominantBaseline="central" className="fill-emerald-300 font-mono text-[15px]">
        {text}
      </text>
    </g>
  );
}

function Caption({ y, children }: { y: number; children: ReactNode }) {
  return (
    <text y={y} textAnchor="middle" className="fill-neutral-400 text-[11px] font-semibold tracking-[0.2em]">
      {children}
    </text>
  );
}

/** A needle over a numbered scale, with coloured bands for the safe and the risky ranges. */
function Gauge({
  value,
  min,
  max,
  start = -135,
  sweep = 270,
  labels,
  ticks,
  format = String,
  bands = [],
  caption,
  readout,
  label,
  children,
}: {
  value: number | null;
  min: number;
  max: number;
  start?: number;
  sweep?: number;
  labels: number[];
  ticks: number[];
  format?: (value: number) => string;
  bands?: Band[];
  caption?: string;
  readout?: string;
  label: string;
  children?: ReactNode;
}) {
  const angle = (value: number) => start + ((clamp(value, min, max) - min) / (max - min)) * sweep;
  return (
    <Housing label={label}>
      {bands.map((band) => (
        <path
          key={band.from}
          d={arc(angle(band.from), angle(band.to), 80)}
          className={cn("fill-none", STROKE[band.tone])}
          strokeWidth="7"
        />
      ))}
      {ticks.map((tick) => {
        const [x1, y1] = at(angle(tick), 84);
        const [x2, y2] = at(angle(tick), 77);
        return <line key={tick} x1={x1} y1={y1} x2={x2} y2={y2} className="stroke-neutral-400" strokeWidth="1.5" />;
      })}
      {labels.map((mark) => {
        const [x1, y1] = at(angle(mark), 84);
        const [x2, y2] = at(angle(mark), 70);
        const [tx, ty] = at(angle(mark), 56);
        return (
          <g key={mark}>
            <line x1={x1} y1={y1} x2={x2} y2={y2} className="stroke-neutral-100" strokeWidth="3" />
            <text x={tx} y={ty} textAnchor="middle" dominantBaseline="central" className="fill-neutral-100 text-[17px] font-semibold">
              {format(mark)}
            </text>
          </g>
        );
      })}
      {caption && <Caption y={-22}>{caption}</Caption>}
      {children}
      {readout !== undefined && <Readout y={46} text={readout} />}
      <Needle angle={angle(value ?? min)} off={value === null} />
    </Housing>
  );
}

const NO_READING = "--";

export function Airspeed({ ms }: { ms: number | null }) {
  return (
    <Gauge
      value={ms}
      min={0}
      max={5}
      labels={steps(0, 5, 1)}
      ticks={steps(0, 5, 0.5)}
      bands={[
        { from: 0, to: 3, tone: "emerald" },
        { from: 3, to: 4.5, tone: "amber" },
        { from: 4.5, to: 5, tone: "red" },
      ]}
      caption="SPD m/s"
      readout={ms === null ? NO_READING : ms.toFixed(1)}
      label="Airspeed"
    />
  );
}

const CHEVRONS = 5;
// m/s for every chevron lit
const CHEVRON_MS = 0.2;

/** Chevrons that light up the way the drone is going, more the faster it climbs or sinks. */
export function ClimbChevrons({ ms }: { ms: number | null }) {
  const lit = ms === null ? 0 : Math.min(CHEVRONS, Math.round(Math.abs(ms) / CHEVRON_MS));
  const up = (ms ?? 0) > 0;
  return (
    <Housing label={ms === null ? "Vertical speed unknown" : `${up ? "Climbing" : "Sinking"} at ${Math.abs(ms).toFixed(1)} m/s`}>
      {steps(1, CHEVRONS, 1).map((index) => {
        const y = index * 13;
        const on = lit >= index;
        return (
          <g key={index} transform="translate(-18 0)">
            <path
              d={`M -22 ${-y + 6} L 0 ${-y - 5} L 22 ${-y + 6}`}
              className={cn("fill-none transition-colors duration-300", on && up ? "stroke-sky-400" : "stroke-neutral-800")}
              strokeWidth="6"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
            <path
              d={`M -22 ${y - 6} L 0 ${y + 5} L 22 ${y - 6}`}
              className={cn("fill-none transition-colors duration-300", on && !up ? "stroke-amber-400" : "stroke-neutral-800")}
              strokeWidth="6"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </g>
        );
      })}
      <line x1="-46" x2="10" className="stroke-neutral-500" strokeWidth="1.5" strokeDasharray="3 3" />
      <text x="40" y="-46" textAnchor="middle" className="fill-neutral-500 text-[11px] font-semibold tracking-widest">
        UP
      </text>
      <text x="40" y="54" textAnchor="middle" className="fill-neutral-500 text-[11px] font-semibold tracking-widest">
        DN
      </text>
      <text x="40" y="0" textAnchor="middle" dominantBaseline="central" className="fill-emerald-300 font-mono text-[16px]">
        {ms === null ? NO_READING : `${ms > 0 ? "+" : ""}${ms.toFixed(1)}`}
      </text>
      <text x="40" y="18" textAnchor="middle" className="fill-neutral-500 text-[10px]">
        m/s
      </text>
    </Housing>
  );
}

const G_MAX = 3;
const G_SEGMENTS = 12;

/** A glowing digital G readout with a segment bar under it. */
export function GDisplay({ g }: { g: number | null }) {
  const lit = g === null ? 0 : Math.round((clamp(g, 0, G_MAX) / G_MAX) * G_SEGMENTS);
  const digits = g === null ? "text-neutral-600" : g > 2.5 ? "fill-red-400" : g > 1.5 ? "fill-amber-300" : "fill-amber-200";
  return (
    <Housing label={g === null ? "G-force unknown" : `${g.toFixed(2)} g`}>
      <rect x="-66" y="-44" width="132" height="88" rx="8" className="fill-black stroke-neutral-700" strokeWidth="1.5" />
      <text x="-56" y="-30" dominantBaseline="central" className="fill-amber-700 text-[10px] font-semibold tracking-widest">
        G-FORCE
      </text>
      <text x="-2" y="-2" textAnchor="middle" dominantBaseline="central" className="fill-amber-950 font-mono text-[36px] font-bold">
        8.88
      </text>
      <text x="-2" y="-2" textAnchor="middle" dominantBaseline="central" className={cn("font-mono text-[36px] font-bold", digits, g === null && "fill-neutral-700")}>
        {g === null ? "-.--" : g.toFixed(2)}
      </text>
      <text x="60" y="4" textAnchor="end" className="fill-amber-700 text-[12px] font-semibold">
        g
      </text>
      {steps(0, G_SEGMENTS - 1, 1).map((index) => {
        const level = ((index + 1) / G_SEGMENTS) * G_MAX;
        const tone = level > 2.5 ? "fill-red-500" : level > 1.5 ? "fill-amber-400" : "fill-emerald-400";
        return (
          <rect
            key={index}
            x={-56 + index * 9.5}
            y="24"
            width="7"
            height="10"
            rx="1.5"
            className={cn("transition-colors duration-300", index < lit ? tone : "fill-neutral-800")}
          />
        );
      })}
    </Housing>
  );
}

/** A fuel gauge, E to F, red where the drone should land. */
export function FuelGauge({ pct, low }: { pct: number; low: number }) {
  return (
    <Gauge
      value={pct}
      min={0}
      max={100}
      start={-70}
      sweep={140}
      labels={[0, 50, 100]}
      ticks={steps(0, 100, 12.5)}
      format={(value) => (value === 0 ? "E" : value === 100 ? "F" : "½")}
      bands={[{ from: 0, to: low, tone: "red" }]}
      readout={`${pct}%`}
      label={`Battery ${pct}%`}
    >
      <g transform="translate(0 -28)" className="fill-neutral-500">
        <rect x="-11" y="-6" width="20" height="12" rx="2" className="fill-none stroke-neutral-500" strokeWidth="2" />
        <rect x="9" y="-3" width="3" height="6" rx="1" />
      </g>
    </Gauge>
  );
}

// Pixels of tape per metre
const TAPE_SCALE = 60;

/** An altitude tape like a glass cockpit's: the scale scrolls past a fixed pointer. */
export function HeightTape({ metres }: { metres: number }) {
  return (
    <Housing label={`Height ${metres.toFixed(2)} m`}>
      <defs>
        <clipPath id="tape-clip">
          <rect x="-50" y="-64" width="100" height="128" rx="6" />
        </clipPath>
      </defs>
      <rect x="-50" y="-64" width="100" height="128" rx="6" className="fill-neutral-900 stroke-neutral-600" strokeWidth="1.5" />
      <g clipPath="url(#tape-clip)">
        <g style={{ transform: `translateY(${metres * TAPE_SCALE}px)` }} className="transition-transform duration-500">
          <rect x="-50" y="0" width="100" height="200" className="fill-amber-950" />
          {steps(-24, 200, 12).map((y) => (
            <line key={y} x1="-50" x2="50" y1={y + 24} y2={y} className="stroke-amber-800/70" strokeWidth="2" />
          ))}
          {steps(0, 4, 0.1).map((m) => {
            const y = -m * TAPE_SCALE;
            const half = Math.round(m * 10) % 5 === 0;
            return (
              <g key={m}>
                <line
                  x1={half ? 32 : 40}
                  x2="50"
                  y1={y}
                  y2={y}
                  className={half ? "stroke-neutral-100" : "stroke-neutral-500"}
                  strokeWidth={half ? 2.5 : 1.5}
                />
                {half && (
                  <text x="28" y={y} textAnchor="end" dominantBaseline="central" className="fill-neutral-200 text-[14px] font-semibold">
                    {m.toFixed(1)}
                  </text>
                )}
              </g>
            );
          })}
        </g>
      </g>
      <path d="M -46 -13 H 14 L 26 0 L 14 13 H -46 Z" className="fill-black stroke-orange-400" strokeWidth="2" />
      <text x="-16" y="0" textAnchor="middle" dominantBaseline="central" className="fill-emerald-300 font-mono text-[17px]">
        {metres.toFixed(2)}
      </text>
      <Caption y={80}>ALT m</Caption>
    </Housing>
  );
}

const GLASS = "M -40 -70 H 40 C 40 -30 6 -14 6 0 C 6 14 40 30 40 70 H -40 C -40 30 -6 14 -6 0 C -6 -14 -40 -30 -40 -70 Z";

/** An hourglass: the sand left on top is the flying time the battery has left. */
export function Hourglass({ minutes, full, low }: { minutes: number; full: number; low: number }) {
  const left = clamp(minutes / full, 0, 1);
  const sand = minutes <= low ? "fill-red-500" : "fill-amber-400";
  return (
    <Housing label={`About ${minutes} minutes of flying left`}>
      <defs>
        <clipPath id="hourglass-clip">
          <path d={GLASS} />
        </clipPath>
      </defs>
      <g transform="scale(0.82)">
        <path d={GLASS} className="fill-neutral-900" />
        <g clipPath="url(#hourglass-clip)">
          <rect x="-50" y={-4 - left * 62} width="100" height={left * 62 + 4} className={cn(sand, "transition-all duration-700")} />
          <rect
            x="-50"
            y={70 - (1 - left) * 62}
            width="100"
            height={(1 - left) * 62 + 4}
            className={cn(sand, "transition-all duration-700")}
          />
          {left > 0 && left < 1 && (
            <line x1="0" x2="0" y1="0" y2="70" className={minutes <= low ? "stroke-red-500" : "stroke-amber-400"} strokeWidth="2" />
          )}
        </g>
        <path d={GLASS} className="fill-none stroke-neutral-400" strokeWidth="3" />
        <line x1="-50" x2="-50" y1="-70" y2="70" className="stroke-amber-900" strokeWidth="5" />
        <line x1="50" x2="50" y1="-70" y2="70" className="stroke-amber-900" strokeWidth="5" />
        <rect x="-56" y="-84" width="112" height="14" rx="4" className="fill-amber-800" />
        <rect x="-56" y="70" width="112" height="14" rx="4" className="fill-amber-800" />
      </g>
    </Housing>
  );
}

const FPS_MAX = 30;
const FPS_BARS = 15;

/** An LED bar meter, like a mixing desk's: more bars light the smoother the video. */
export function FrameBars({ fps, smooth }: { fps: number | null; smooth: number }) {
  const lit = fps === null ? 0 : Math.round((clamp(fps, 0, FPS_MAX) / FPS_MAX) * FPS_BARS);
  return (
    <Housing label={fps === null ? "No video" : `${Math.round(fps)} frames a second`}>
      <rect x="-62" y="-52" width="124" height="104" rx="8" className="fill-black stroke-neutral-700" strokeWidth="1.5" />
      {steps(0, FPS_BARS - 1, 1).map((index) => {
        const level = ((index + 1) / FPS_BARS) * FPS_MAX;
        const tone = level <= smooth * 0.66 ? "fill-red-500" : level <= smooth ? "fill-amber-400" : "fill-emerald-400";
        const height = 14 + index * 2.6;
        return (
          <rect
            key={index}
            x={-55 + index * 7.4}
            y={10 - height}
            width="5"
            height={height}
            rx="1.5"
            className={cn("transition-colors duration-300", index < lit ? tone : "fill-neutral-800")}
          />
        );
      })}
      <text x="-55" y="22" className="fill-neutral-500 text-[10px]">
        0
      </text>
      <text x="55" y="22" textAnchor="end" className="fill-neutral-500 text-[10px]">
        30
      </text>
      <text y="40" textAnchor="middle" dominantBaseline="central" className="fill-emerald-300 font-mono text-[18px]">
        {fps === null ? NO_READING : Math.round(fps)}
        <tspan className="fill-neutral-500 text-[10px]"> FPS</tspan>
      </text>
    </Housing>
  );
}

/** An oscilloscope: the newest frame's blip sits further right the older it is. */
export function LagScope({ ms }: { ms: number | null }) {
  const seconds = ms === null ? null : ms / 1000;
  const x = -56 + clamp(seconds ?? 0, 0, 1) * 112;
  const trace =
    seconds === null
      ? "stroke-neutral-600"
      : seconds > 0.6
        ? "stroke-red-400"
        : seconds > 0.3
          ? "stroke-amber-300"
          : "stroke-emerald-300";
  const path =
    seconds === null ? "M -64 14 H 64" : `M -64 14 H ${x - 8} L ${x - 4} -26 L ${x + 1} 32 L ${x + 5} 6 L ${x + 8} 14 H 64`;
  return (
    <Housing label={ms === null ? "No video" : `The video is ${ms} ms behind`}>
      <rect x="-64" y="-48" width="128" height="96" rx="8" className="fill-emerald-950/70 stroke-neutral-700" strokeWidth="1.5" />
      {steps(-32, 32, 16).map((y) => (
        <line key={`h${y}`} x1="-64" x2="64" y1={y} y2={y} className="stroke-emerald-900/70" strokeWidth="1" />
      ))}
      {steps(-56, 56, 28).map((gx) => (
        <line key={`v${gx}`} x1={gx} x2={gx} y1="-48" y2="48" className="stroke-emerald-900/70" strokeWidth="1" />
      ))}
      <path d={path} className={cn("fill-none opacity-30", trace)} strokeWidth="6" strokeLinejoin="round" />
      <path d={path} className={cn("fill-none", trace)} strokeWidth="2" strokeLinejoin="round" />
      <text x="-58" y="-36" dominantBaseline="central" className="fill-emerald-600 text-[10px] font-semibold tracking-widest">
        LAG
      </text>
      <text x="58" y="-36" textAnchor="end" dominantBaseline="central" className="fill-emerald-300 font-mono text-[13px]">
        {ms === null ? NO_READING : ms < 1000 ? `${ms}ms` : `${Math.round(ms / 1000)}s`}
      </text>
      {(
        [
          [-56, "0"],
          [0, ".5"],
          [56, "1s"],
        ] as const
      ).map(([tx, text]) => (
        <text key={text} x={tx} y="40" textAnchor="middle" dominantBaseline="central" className="fill-emerald-700 text-[10px]">
          {text}
        </text>
      ))}
    </Housing>
  );
}

/** A stopwatch: the big hand sweeps the seconds, the small dial counts the minutes. */
export function Stopwatch({ seconds }: { seconds: number }) {
  return (
    <Housing label={`Motors have run ${Math.floor(seconds / 60)} min ${seconds % 60} s`}>
      {steps(0, 59, 1).map((tick) => {
        const major = tick % 5 === 0;
        const [x1, y1] = at(tick * 6, 84);
        const [x2, y2] = at(tick * 6, major ? 72 : 78);
        return (
          <line
            key={tick}
            x1={x1}
            y1={y1}
            x2={x2}
            y2={y2}
            className={major ? "stroke-neutral-100" : "stroke-neutral-500"}
            strokeWidth={major ? 3 : 1.5}
          />
        );
      })}
      {steps(10, 60, 10).map((mark) => {
        const [x, y] = at(mark * 6, 58);
        return (
          <text key={mark} x={x} y={y} textAnchor="middle" dominantBaseline="central" className="fill-neutral-100 text-[16px] font-semibold">
            {mark}
          </text>
        );
      })}
      {/* Minutes, up to a full battery */}
      <g transform="translate(0 30)">
        <circle r="20" className="fill-neutral-900 stroke-neutral-600" strokeWidth="1.5" />
        {steps(0, 14, 1).map((tick) => {
          const [x1, y1] = at(tick * 24, 18);
          const [x2, y2] = at(tick * 24, tick % 5 === 0 ? 12 : 15);
          return <line key={tick} x1={x1} y1={y1} x2={x2} y2={y2} className="stroke-neutral-400" strokeWidth="1.5" />;
        })}
        <g style={spin((seconds / 60) * 24)} className="transition-transform duration-500">
          <line y1="2" y2="-16" className="stroke-orange-500" strokeWidth="2.5" strokeLinecap="round" />
        </g>
        <circle r="3" className="fill-neutral-400" />
      </g>
      <Caption y={-24}>MOTORS</Caption>
      <g style={spin(seconds * 6)} className="transition-transform duration-500">
        <line y1="20" y2="-80" className="stroke-orange-500" strokeWidth="2.5" strokeLinecap="round" />
        <circle cy="14" r="5" className="fill-orange-500" />
      </g>
      <circle r="6" className="fill-neutral-800 stroke-orange-500" strokeWidth="2" />
    </Housing>
  );
}

const GROUND_Y = 52;
const SKY_Y = -62;
const RADAR_RANGE_M = 3;

/** A side view of the drone above the floor, as its downward sensor measures it. */
export function FloorRadar({ metres }: { metres: number | null }) {
  const mark = (m: number) => GROUND_Y - 10 - (clamp(m, 0, RADAR_RANGE_M) / RADAR_RANGE_M) * (GROUND_Y - 10 - SKY_Y);
  const y = mark(metres ?? 0);
  return (
    <Housing label={metres === null ? "On the floor" : `${metres.toFixed(2)} m above the floor`}>
      <defs>
        <clipPath id="radar-clip">
          <circle r="86" />
        </clipPath>
      </defs>
      <g clipPath="url(#radar-clip)">
        <rect x="-100" y={GROUND_Y} width="200" height="60" className="fill-amber-950" />
        {steps(-100, 112, 14).map((x) => (
          <line key={x} x1={x} y1={GROUND_Y} x2={x - 12} y2={GROUND_Y + 14} className="stroke-amber-800" strokeWidth="2" />
        ))}
        <line x1="-100" x2="100" y1={GROUND_Y} y2={GROUND_Y} className="stroke-amber-500" strokeWidth="2.5" />
        {[1, 2, 3].map((m) => (
          <g key={m}>
            <line x1="-100" x2="100" y1={mark(m)} y2={mark(m)} className="stroke-neutral-800" strokeWidth="1" strokeDasharray="3 5" />
            <text x="38" y={mark(m)} dominantBaseline="central" className="fill-neutral-400 text-[14px] font-semibold">
              {m}m
            </text>
          </g>
        ))}
      </g>
      {metres !== null && (
        <line x1="-10" x2="-10" y1={y + 8} y2={GROUND_Y} className="stroke-emerald-400" strokeWidth="2" strokeDasharray="4 3" />
      )}
      <g style={{ transform: `translate(-10px, ${y}px)` }} className="transition-transform duration-500">
        <line x1="-26" x2="26" y1="-4" y2="-4" className="stroke-neutral-300" strokeWidth="3" />
        <rect x="-12" y="-6" width="24" height="12" rx="4" className="fill-neutral-200" />
        <ellipse cx="-26" cy="-9" rx="12" ry="2.5" className="fill-sky-300/80" />
        <ellipse cx="26" cy="-9" rx="12" ry="2.5" className="fill-sky-300/80" />
        <circle cy="3" r="2.5" className="fill-emerald-400" />
      </g>
    </Housing>
  );
}

// Degrees of tilt per unit of the level's drawing
const LEVEL_SCALE = 2.2;

/** A bubble level: the bubble runs off-centre as the drone tilts. */
export function BubbleLevel({ pitch, roll, warnAt }: { pitch: number | null; roll: number | null; warnAt: number }) {
  const known = pitch !== null && roll !== null;
  const tilt = known ? Math.hypot(pitch, roll) : 0;
  const reach = Math.min(tilt * LEVEL_SCALE, 70);
  const [x, y] = known && tilt > 0 ? [(roll / tilt) * reach, (-pitch / tilt) * reach] : [0, 0];
  const warn = tilt > warnAt;
  return (
    <Housing label={known ? `Tilted ${Math.round(tilt)}°` : "Tilt unknown"}>
      <circle r="80" className="fill-lime-950/50" />
      <line x1="-80" x2="80" className="stroke-neutral-700" strokeWidth="1.5" />
      <line y1="-80" y2="80" className="stroke-neutral-700" strokeWidth="1.5" />
      {[10, 20, 30].map((degrees) => (
        <g key={degrees}>
          <circle r={degrees * LEVEL_SCALE} className="fill-none stroke-neutral-500" strokeWidth="1.5" />
          <text x={degrees * LEVEL_SCALE * 0.71 + 3} y={-degrees * LEVEL_SCALE * 0.71 - 3} className="fill-neutral-400 text-[11px]">
            {degrees}°
          </text>
        </g>
      ))}
      <circle r={warnAt * LEVEL_SCALE} className="fill-none stroke-amber-500/70" strokeWidth="2" strokeDasharray="4 4" />
      <g style={{ transform: `translate(${x}px, ${y}px)` }} className="transition-transform duration-500">
        <circle
          r="13"
          className={
            known ? (warn ? "fill-amber-400/80 stroke-amber-200" : "fill-emerald-400/80 stroke-emerald-200") : "fill-neutral-600 stroke-neutral-500"
          }
          strokeWidth="2"
        />
        <circle cx="-4" cy="-4" r="3.5" className="fill-white/70" />
      </g>
    </Housing>
  );
}

/** Wi-Fi arcs, one more lit the fresher the video. */
export function LinkSignal({ bars }: { bars: number }) {
  const weak = bars <= 1;
  return (
    <Housing label={`Link ${bars} of 4`}>
      <g transform="translate(0 30)">
        <circle r="9" className={bars === 0 ? "fill-neutral-700" : weak ? "fill-amber-400" : "fill-emerald-400"} />
        {[28, 50, 72].map((radius, index) => (
          <path
            key={radius}
            d={arc(-42, 42, radius)}
            className={cn(
              "fill-none transition-colors duration-500",
              bars >= index + 2 ? (weak ? "stroke-amber-400" : "stroke-emerald-400") : "stroke-neutral-700",
            )}
            strokeWidth="11"
            strokeLinecap="round"
          />
        ))}
      </g>
      <Caption y={64}>LINK</Caption>
    </Housing>
  );
}

// Degrees of pitch per unit of the instrument's drawing
const PITCH_SCALE = 2.5;

/** The artificial horizon: sky and ground tilt with the drone's roll and slide with its pitch. */
export function AttitudeIndicator({ pitch, roll }: { pitch: number; roll: number }) {
  const shift = clamp(pitch * PITCH_SCALE, -60, 60);
  return (
    <Housing label={`Pitch ${pitch}°, roll ${roll}°`}>
      <defs>
        <clipPath id="attitude-clip">
          <circle r="86" />
        </clipPath>
      </defs>
      <g clipPath="url(#attitude-clip)">
        <g style={{ transform: `rotate(${-roll}deg) translateY(${shift}px)` }} className="transition-transform duration-500">
          <rect x="-200" y="-300" width="400" height="300" className="fill-sky-600" />
          <rect x="-200" y="0" width="400" height="300" className="fill-amber-800" />
          <line x1="-200" x2="200" className="stroke-white" strokeWidth="2.5" />
          {[-20, -10, 10, 20].map((step) => (
            <g key={step}>
              <line
                x1={Math.abs(step) === 10 ? -16 : -28}
                x2={Math.abs(step) === 10 ? 16 : 28}
                y1={-step * PITCH_SCALE}
                y2={-step * PITCH_SCALE}
                className="stroke-white/80"
                strokeWidth="2"
              />
              <text x="34" y={-step * PITCH_SCALE} dominantBaseline="central" className="fill-white/80 text-[11px]">
                {Math.abs(step)}
              </text>
            </g>
          ))}
        </g>
      </g>
      {[-60, -45, -30, -20, -10, 0, 10, 20, 30, 45, 60].map((angle) => {
        const major = angle % 30 === 0;
        const [x1, y1] = at(angle, 86);
        const [x2, y2] = at(angle, major ? 72 : 78);
        return <line key={angle} x1={x1} y1={y1} x2={x2} y2={y2} className="stroke-white" strokeWidth={major ? 3 : 2} />;
      })}
      <g style={spin(-roll)} className="transition-transform duration-500">
        <path d="M 0 -70 L -7 -58 L 7 -58 Z" className="fill-orange-400" />
      </g>
      <path
        d="M -54 0 H -18 L 0 12 L 18 0 H 54"
        className="fill-none stroke-orange-400"
        strokeWidth="5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <circle r="4" className="fill-orange-400" />
    </Housing>
  );
}

const CARDINALS: Record<number, string> = { 0: "N", 90: "E", 180: "S", 270: "W" };

/** A heading indicator: the card turns so the drone's heading sits under the mark at the top. */
export function Compass({ yaw }: { yaw: number | null }) {
  const turn = yaw === null ? 0 : heading(yaw);
  return (
    <Housing label={`Heading ${turn}°`}>
      <g style={spin(-turn)} className="transition-transform duration-500">
        {steps(0, 355, 5).map((degrees) => {
          const major = degrees % 30 === 0;
          const [x1, y1] = at(degrees, 84);
          const [x2, y2] = at(degrees, major ? 72 : degrees % 10 === 0 ? 77 : 80);
          return (
            <line
              key={degrees}
              x1={x1}
              y1={y1}
              x2={x2}
              y2={y2}
              className={major ? "stroke-neutral-100" : "stroke-neutral-500"}
              strokeWidth={major ? 3 : 1.5}
            />
          );
        })}
        {steps(0, 330, 30).map((degrees) => {
          const letter = CARDINALS[degrees];
          return (
            <text
              key={degrees}
              transform={`rotate(${degrees}) translate(0 -58)`}
              textAnchor="middle"
              dominantBaseline="central"
              className={cn(
                "font-semibold",
                letter ? "text-[20px]" : "text-[14px]",
                letter === "N" ? "fill-red-500" : letter ? "fill-neutral-100" : "fill-neutral-400",
              )}
            >
              {letter ?? degrees / 10}
            </text>
          );
        })}
      </g>
      <path d="M 0 -74 L -7 -90 L 7 -90 Z" className="fill-orange-400" />
      {/* The drone from above, nose up */}
      <g className="fill-none stroke-orange-400" strokeWidth="3">
        <line x1="-14" y1="-14" x2="14" y2="14" />
        <line x1="14" y1="-14" x2="-14" y2="14" />
        {[
          [-14, -14],
          [14, -14],
          [-14, 14],
          [14, 14],
        ].map(([x, y]) => (
          <circle key={`${x} ${y}`} cx={x} cy={y} r="8" />
        ))}
      </g>
      <path d="M 0 -30 L -6 -20 L 6 -20 Z" className="fill-orange-400" />
    </Housing>
  );
}

// The thermometer's scale, from room temperature to where the Tello stops flying
const THERMO_MIN = 20;
const THERMO_MAX = 100;
const TUBE_TOP = -70;
const TUBE_BOTTOM = 34;
const BULB_Y = 52;

/** A thermometer: the red rises with the drone's hottest sensor, marked where it gets warm and too hot. */
export function Thermometer({ celsius }: { celsius: number | null }) {
  const level = (value: number) =>
    TUBE_BOTTOM - ((clamp(value, THERMO_MIN, THERMO_MAX) - THERMO_MIN) / (THERMO_MAX - THERMO_MIN)) * (TUBE_BOTTOM - TUBE_TOP);
  const top = celsius === null ? TUBE_BOTTOM : level(celsius);
  const liquid =
    celsius !== null && celsius >= HOT_C ? "fill-red-500" : celsius !== null && celsius >= WARM_C ? "fill-orange-500" : "fill-red-400";
  return (
    <Housing label={celsius === null ? "Temperature unknown" : `${celsius} °C`}>
      <g transform="translate(-14 0)">
        <rect
          x="-13"
          y={TUBE_TOP - 10}
          width="26"
          height={BULB_Y - TUBE_TOP + 10}
          rx="13"
          className="fill-neutral-800 stroke-neutral-500"
          strokeWidth="2.5"
        />
        <circle cy={BULB_Y} r="22" className="fill-neutral-800 stroke-neutral-500" strokeWidth="2.5" />
        <circle cy={BULB_Y} r="16" className={cn(liquid, "transition-colors")} />
        <rect x="-6" y={top} width="12" height={BULB_Y - top} rx="6" className={cn(liquid, "transition-all duration-700")} />
        {steps(THERMO_MIN, THERMO_MAX, 20).map((value) => (
          <g key={value}>
            <line x1="18" x2="28" y1={level(value)} y2={level(value)} className="stroke-neutral-300" strokeWidth="2.5" />
            <text x="34" y={level(value)} dominantBaseline="central" className="fill-neutral-200 text-[15px] font-semibold">
              {value}
            </text>
          </g>
        ))}
        <line x1="-28" x2="-17" y1={level(WARM_C)} y2={level(WARM_C)} className="stroke-amber-500" strokeWidth="4" strokeLinecap="round" />
        <line x1="-28" x2="-17" y1={level(HOT_C)} y2={level(HOT_C)} className="stroke-red-500" strokeWidth="4" strokeLinecap="round" />
      </g>
      <text x="62" y={BULB_Y + 6} textAnchor="middle" className="fill-neutral-400 text-[12px] font-semibold">
        °C
      </text>
    </Housing>
  );
}
