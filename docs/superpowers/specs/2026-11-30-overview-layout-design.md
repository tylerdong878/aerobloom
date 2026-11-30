# Overview dashboard layout

## Why

The garden map takes most of the Overview, and the drone camera card appears only while the
drone is connected, which makes the right column taller and the page jump. The map then
stretches to match. The Overview should be a stable, glanceable page centred on the selected
bed.

## Goals

- Nothing appears or disappears with the drone's connection; panels keep their place.
- The map is a compact bed picker that keeps the beds' real rows and columns.
- The selected bed's inspection photo and readings get the main space.

Non-goals: changing the Drone page, the bed detail page, or any data/polling.

## Approaches

1. Keep today's two columns, rebalanced to 50/50, camera removed. Smallest change, but the map
   still sets the page height and the photo stays secondary.
2. Map as one short full-width row of horizontal tiles, photo and readings below. Most room for
   detail, but loses the garden's grid and breaks past one row of beds.
3. **Chosen:** left column with the drone strip, the map and the watering controls; right column
   with the inspection photo and the plant panel. The map becomes a picker sized to its tiles, and
   the bed you're looking at gets the other half. First sketched as 1/3 and 2/3; changed to an even
   half split (decided).

The live camera leaves the Overview for good (decided): it lives on the Drone page, which already
has it with flight history and an offline state.

## Design

```
[ air temp · humidity ]                                  (drone item moves into the strip)
┌ Drone strip ─────────┐ ┌ Inspection photo (large) ─────────┐
├ Garden map           ┤ │                                   │
│ small bed tiles      │ ├ Plant panel ──────────────────────┤
│                      │ │ soil · air · light                │
├ Water Bed N│Schedule ┤ │                                   │
│                      │ └───────────────────────────────────┘
└──────────────────────┘
[ Recent events ]
```

- **Grid:** `lg` two equal columns (1fr / 1fr), items aligned to the top so neither column
  stretches the other. Below `lg`, one column in the order above.
- **Drone strip:** a small card, always shown. Status dot, battery, where the drone is (on the
  pad / flying / inspecting Bed N), the current flight's progress (the existing `Mission`), a
  "Fly to Bed N" or "Stop" button, and a link to the Drone page for the live camera. When the
  drone isn't connected it says so, with the fly button disabled.
- **Garden map:** sized to its tiles, no longer filling the column. Tiles show the status dot, a
  small photo thumbnail (or sprouts), the plant name and the bed number. Bed selection and the
  "Add bed" tile still work the same way.
- **Watering and schedule:** side by side under the map, as today.
- **Right column:** the inspection photo first, then the plant panel, both unchanged inside.
- Recent events and the bed form stay as they are.

## My calls (correct any)

- "Photo of Bed N from here" (a still from the live camera) moves off the Overview. Without the
  video beside it you can't see what you'd capture; it stays on the Drone page.
- The map's home pad goes, since the drone strip now says where the drone is.
- At half width the map header still fits the status legend and the tiles still fit the waypoint
  label, so both stay where they are.
- The drone item in the top status line goes, since the strip replaces it.

## Left to the builder

Exact tile sizes, thumbnail size, and spacing, within the layout above.
