# Overview dashboard layout

## Why

The garden map took most of the Overview, and the drone camera card appeared only while the
drone was connected, which made the right column taller and the page jump. The map then
stretched to match. The Overview should be a stable page where every panel fits on one screen.

## Goals

- Nothing appears or disappears with the drone's connection; panels keep their place and size.
- The live drone camera stays on the Overview (decided, revising an earlier call to move it to
  the Drone page only).
- On a desktop window every panel fits without scrolling (decided); checked at 1440×900 and
  1280×800.
- The map is a compact bed picker that keeps the beds' real rows and columns.

Non-goals: changing the Drone page, the bed detail page, or any data/polling.

## Approaches

1. Two columns, map on one side, photo and readings on the other, camera removed. First built
   (as a half split with a compact drone strip), then dropped: the camera is wanted on the
   Overview.
2. Two rows: camera and inspection photo side by side, map and plant panel below. Both rows need
   more height than a laptop window has.
3. **Chosen:** three columns sized to the window: map and watering; the selected bed's photo and
   readings; the drone camera and Recent. In each column one panel takes the leftover height.

## Design

```
┌ Garden map ────────┐ ┌ Inspection photo ─┐ ┌ Drone camera ─────┐
│ small bed tiles    │ │ (fills)           │ │ 4:3 view / offline│
│ open ground (fills)│ │                   │ │ Fly · Photo       │
│                    │ ├ Plant panel ──────┤ ├ Recent ───────────┤
├ Water Bed N        ┤ │ soil · air · light│ │ (fills)           │
├ Schedule           ┤ │                   │ │                   │
└────────────────────┘ └───────────────────┘ └───────────────────┘
```

- **xl (1280 px and up):** three columns, 1.2fr / 1fr / 1fr. The page is at least the window's
  height (less the header and the layout's margin and padding). The map's open ground, the
  inspection photo and Recent take up the slack. No card shrinks below its content, so a short
  window scrolls rather than clipping a panel.
- **lg:** two columns at their natural height. **Below lg:** one column, in the order map,
  watering, photo, plant panel, camera, Recent.
- **Drone camera:** always shown. While the bridge isn't streaming, a placeholder of the same
  size says "Checking the drone…", "Can't reach the drone" or "Drone not connected", the badge
  says Offline, and the fly and photo buttons are disabled. The badge says "Simulated" instead
  of "Live" for the simulator. The buttons sit side by side only where the card is wide enough.
- **Garden map:** tiles keep their size (a small 4:3 thumbnail or sprouts); no home pad.
- **Watering and schedule:** stacked when the column is narrow, side by side when it's wide.
- **Recent:** a vertical list of the last 6 events, under the camera.

## My calls (correct any)

- The top status line (air temperature and humidity, the drone, Simulation) goes. The plant
  panel already shows the air reading, the camera card shows the drone, and its badge says
  Simulated.
- The plant panel's "Last inspection" row goes; the time is under the inspection photo just
  above it. Its description sits under the header's actions so it keeps to one line.
- The map's home pad goes, since the camera card shows the drone.

## Left to the builder

Exact tile sizes, thumbnail size, and spacing, within the layout above.
