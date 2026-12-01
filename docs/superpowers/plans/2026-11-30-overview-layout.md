# Overview Layout Implementation Plan

> **Superseded.** This plan built the half split with a drone strip. The camera was then kept on the
> Overview in a three-column layout that fits the window; the spec describes what shipped.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rearrange the Overview into a stable half split: drone strip, garden map and watering on the left; inspection photo and plant panel on the right; no live camera.

**Architecture:** A new `DroneStrip` card replaces the dashboard's use of `DroneCamera` (which stays for the Drone page). `GardenMap` loses its home pad and its fill-the-column behaviour. `DashboardView` gets the new grid and drops the camera-photo wiring.

**Tech Stack:** Next.js (app router, client components), React, Tailwind, shadcn/base-ui components in `components/ui`.

**Spec:** `docs/superpowers/specs/2026-11-30-overview-layout-design.md`

## Global Constraints

- The frontend has no test runner. Each task is verified with `npx tsc --noEmit -p .` and `npx eslint <files>` from `app/frontend`, plus the browser check in Task 3.
- Work on a branch, `app/overview-layout`, not `main`.
- Commit messages follow the repo's style (`app: ...`). No Claude co-author or "Generated with" trailers.
- Don't change the Drone page (`app/(app)/drone/drone-view.tsx`), `drone-camera.tsx`, the bed detail page, or any polling.
- Comments in this codebase say why, in plain sentences; match that.

## Review Focus

1. **Drone status still loading (`undefined`) or backend unreachable (`null`):** the strip still renders, shows "Checking the drone…" or "Can't reach the drone", and the fly button is disabled. The layout doesn't shift once the status arrives.
2. **No beds (`selectedId === null`):** the fly button is disabled and reads "Add a bed first". The right column is empty and the left column doesn't stretch.
3. **A flight or tour is running while the user selects another bed:** the strip shows Stop, not "Fly to Bed N", because `flying` counts `drone.tour` as well as `mission.active`.
4. **Long plant names and waypoints at half width (about 1024 px):** tiles truncate rather than overflow the grid.
5. **Below `lg`:** a single column in the order drone strip, map, water/schedule, photo, plant panel.

---

### Task 1: `DroneStrip` component

**Files:**
- Create: `app/frontend/app/dashboard/drone-strip.tsx`

**Interfaces:**
- Consumes: `DroneStatus` from `@/lib/client`; `Mission` from `./drone-camera` (`{ mission: DroneMission; tour: string | null }`).
- Produces:
  ```ts
  export function DroneStrip(props: {
    drone: DroneStatus | null | undefined; // as useDrone returns
    bedId: number | null;                   // the selected bed, the one a flight inspects
    onFly: () => void;
    onStop: () => void;
    flightError: string | null;
  }): JSX.Element
  ```

- [ ] **Step 1: Create the branch**

Run: `git switch -c app/overview-layout`

- [ ] **Step 2: Implement `DroneStrip`**

- A `Card size="sm"`, always rendered.
- **One row:**
  - A status dot: emerald when connected, otherwise `bg-muted-foreground/40`.
  - A line of text:
    - `undefined`: "Checking the drone…"
    - `null`: "Can't reach the drone"
    - Not connected: "Drone not connected"
    - Connected, flying with a mission: `Out inspecting Bed ${mission.bed_id}`
    - Connected, otherwise: "Drone flying" when `telemetry.height_cm > 0`, else "Drone on the pad". This is the `droneWhere` logic moved out of `dashboard-view.tsx`.
  - Battery `· ${battery_pct}%` when telemetry is present, amber dot below 20% (same `LOW_BATTERY_PCT` as `drone-camera.tsx`).
  - A `Simulation` badge when `drone.sim`.
- **Right side of the row:**
  - A ghost link button, "Live camera", to `/drone`. Use the same `render={<Link href=… />} nativeButton={false}` pattern as `plant-panel.tsx`.
  - Then a small button: "Stop" (`SquareIcon`) when `flying = (mission?.active ?? false) || drone.tour !== null`. Otherwise "Fly to Bed N" (`PlaneTakeoffIcon`), or "Add a bed first" when `bedId === null`. Disabled unless connected and `bedId !== null`.
- **Below the row:**
  - `<Mission mission tour />` when `drone?.mission`.
  - `flightError` in `text-sm text-destructive`.
- Let the row wrap (`flex-wrap`) so the buttons drop below the text on narrow screens.

- [ ] **Step 3: Verify**

Run: `npx tsc --noEmit -p . && npx eslint app/dashboard/drone-strip.tsx`
Expected: no output, exit 0.

- [ ] **Step 4: Commit**

```bash
git add app/dashboard/drone-strip.tsx
git commit -m "app: compact drone strip for the overview"
```

### Task 2: Garden map as a compact picker

**Files:**
- Modify: `app/frontend/app/dashboard/garden-map.tsx`

**Interfaces:**
- Produces: `GardenMap` props without `drone`, so they're `{ beds, error, selectedId, onSelect, onAdd }`. Task 3 relies on this.

The working tree already has a partial fix in this file: the bed grid no longer has `flex-1`, the tile photo is `aspect-[4/3]`, and the home pad row has `mt-auto`. Build on it.

- [ ] **Step 1: Make the edits**
  - Drop the `drone` prop and the `Quadcopter` component.
  - Delete the home pad row, including the `mt-auto` div.
  - `Card className="h-full"` becomes a plain `Card`. Drop `flex-1` from the `CardContent` and from the inner bordered div.
  - Remove the grid's "Natural height" comment, since the card no longer stretches.
  - Keep `auto-rows-fr`, the legend in the header, and the waypoint label on tiles.

- [ ] **Step 2: Verify**

Run: `npx tsc --noEmit -p . 2>&1 | grep -v dashboard-view; npx eslint app/dashboard/garden-map.tsx`
Expected: eslint clean. tsc errors only in `dashboard-view.tsx` (the `drone` prop), which Task 3 fixes.

- [ ] **Step 3: Commit** (together with Task 3, so the tree type-checks at every commit; stage and hold the change)

### Task 3: Overview grid

**Files:**
- Modify: `app/frontend/app/dashboard/dashboard-view.tsx`

**Interfaces:**
- Consumes: `DroneStrip` (Task 1), `GardenMap` without `drone` (Task 2).

- [ ] **Step 1: Make the edits**
  - **Grid:** `lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]` becomes `lg:grid-cols-2 lg:items-start`.
  - **Left column:** `<DroneStrip drone={drone} bedId={selectedId} onFly=… onStop=… flightError={flight.error} />`, then `GardenMap`, then the existing water/schedule grid and the watering error.
  - **Right column:** `InspectionPhoto` first, then `PlantPanel`.
  - **`InspectionPhoto` props:** pass `uploading={false}` and `error={photos.error ?? null}`.
  - **Remove:**
    - The `DroneCamera` render and import.
    - `useInspection`, `inspection`, `upload` and `uploading`.
    - The `droneInspectPhoto` import.
    - `droneWhere`.
    - The drone `<span>` and the `Simulation` badge in the top status line, which keeps only the air reading.
  - **Keep:** `flying`, `wasFlying` and `watchingPhotos`, since they still reload photos after a flight.

- [ ] **Step 2: Verify the build**

Run: `npx tsc --noEmit -p . && npx eslint app/dashboard`
Expected: exit 0.

- [ ] **Step 3: Check it in the browser** (use the `run` skill to start the app, with the backend in sim mode so the drone connects)
  - **At 1440 px:** two equal columns. The map ends after its tiles with no stretched photos. The strip says "Drone on the pad · N%", with "Fly to Bed N" and "Live camera".
  - **Drone stopped:** the strip says "Drone not connected", and no panel moves or resizes.
  - **Start a flight:** progress appears in the strip and Stop replaces Fly.
  - **At 390 px:** a single column in the Review Focus order.

- [ ] **Step 4: Commit**

```bash
git add app/dashboard/garden-map.tsx app/dashboard/dashboard-view.tsx ../../docs/superpowers
git commit -m "app: overview as a half split with the drone strip, camera on the Drone page"
```
