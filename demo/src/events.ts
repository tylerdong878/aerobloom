// Interactions in public/app-demo.mp4, recovered from the frames because the
// recording has no cursor. Times are seconds into the source video and
// positions are source pixels (2560x1600).

export const SOURCE_W = 2560;
export const SOURCE_H = 1600;

/** The recording ends with the desktop as capture stops; cut before it. */
export const TRIM_END = 205.0;

type Common = {
  t: number;
  x: number;
  y: number;
  /** override the zoom picked for this event's run */
  zoom?: number;
  /** move the cursor here, but don't zoom for it */
  noZoom?: boolean;
  /** zoom out briefly after this event, even if another follows soon */
  breakAfter?: boolean;
  /** seconds to hold the zoom after this event, if it ends its run */
  hold?: number;
  /** seconds before this event the camera starts moving (default 0.75) */
  lead?: number;
  what?: string;
};

export type DemoEvent =
  | (Common & { type: "click" | "hover" | "type" | "key" })
  | (Common & {
      type: "drag";
      t2: number;
      x2: number;
      y2: number;
      path?: [number, number, number][];
      /** hold each path point until the next (sync to the recording's frames) */
      step?: boolean;
    })
  /** cursor follows `path` ([t, x, y] points) with no click and no zoom */
  | (Common & { type: "move"; path: [number, number, number][] });

export const EVENTS: DemoEvent[] = [
  {
    t: 0.33,
    type: "hover",
    x: 1078,
    y: 776,
    what: "cursor over empty 'Add bed' grid cell",
  },
  { t: 1.28, type: "hover", x: 1078, y: 470, what: "enters Basil tile" },
  { t: 1.87, type: "click", x: 1078, y: 388, what: "Basil (Bed 2) tile" },
  { t: 3.3, type: "click", x: 1526, y: 390, what: "Lettuce (Bed 3) tile" },
  { t: 4.79, type: "click", x: 632, y: 774, what: "Pepper (Bed 4) tile" },
  { t: 5.75, type: "hover", x: 1000, y: 770, what: "enters 'Add bed' cell" },
  {
    t: 6.28,
    type: "click",
    x: 1078,
    y: 780,
    what: "'+ Add bed' empty grid cell",
  },
  {
    t: 7.99,
    type: "click",
    x: 2300,
    y: 148,
    what: "Plant combobox 'Search plants' in Add bed sheet",
  },
  {
    // timed to the list highlight, which steps Basil -> Pepper 9.03-9.51 s
    t: 8.97,
    type: "move",
    x: 2290,
    y: 186,
    what: "sweeps down the plant list and out the bottom",
    path: [
      [8.97, 2290, 186],
      [9.02, 2282, 204],
      [9.085, 2274, 242],
      [9.135, 2266, 279],
      [9.172, 2258, 316],
      [9.22, 2249, 354],
      [9.287, 2239, 391],
      [9.352, 2229, 428],
      [9.412, 2218, 466],
      [9.464, 2207, 503],
      [9.555, 2192, 524],
    ],
  },
  {
    t: 9.78,
    type: "hover",
    x: 2130,
    y: 534,
    what: "cursor leaves list, faint hover on Caretaker 'None'",
  },
  {
    t: 10.48,
    type: "click",
    x: 2130,
    y: 534,
    what: "click outside the plant list",
  },
  { t: 12.05, type: "click", x: 1650, y: 150, what: "dismiss Add bed sheet" },
  {
    t: 13.33,
    type: "click",
    x: 632,
    y: 390,
    what: "Tomato (Bed 1) tile",
  },
  {
    t: 14.55,
    type: "hover",
    x: 1100,
    y: 470,
    what: "cursor passes through Basil tile",
  },
  {
    t: 16.03,
    type: "click",
    x: 1994,
    y: 1514,
    what: "'Fly to Bed 1 and inspect' button",
  },
  {
    t: 17.77,
    type: "hover",
    x: 1700,
    y: 1300,
    what: "cursor leaves Fly button",
  },
  { t: 18.44, type: "hover", x: 800, y: 760, what: "passes over Pepper tile" },
  {
    t: 19.0,
    type: "hover",
    x: 130,
    y: 256,
    what: "sidebar 'Drone' item hovered",
  },
  { t: 19.58, type: "click", x: 130, y: 254, what: "sidebar 'Drone' nav item" },
  {
    t: 24.55,
    type: "hover",
    x: 140,
    y: 296,
    what: "on Drone page: cursor briefly crosses sidebar",
  },
  {
    t: 105.4,
    type: "hover",
    x: 130,
    y: 213,
    what: "cursor enters sidebar from below/right: 'Sensors' row",
  },
  { t: 106.2, type: "click", x: 120, y: 170, what: "sidebar 'Beds' link" },
  {
    t: 108.0,
    type: "hover",
    x: 880,
    y: 860,
    what: "cursor crossing the inspection photo to the thumbnails",
  },
  {
    t: 108.75,
    type: "hover",
    x: 1104,
    y: 1006,
    what: "thumbnail 6 of 7 hover brighten",
  },
  { t: 109.45, type: "click", x: 1104, y: 1006, what: "thumbnail 6 of 7" },
  { t: 110.0, type: "hover", x: 1024, y: 1006, what: "thumbnail 5 hover" },
  { t: 110.6, type: "click", x: 1024, y: 1006, what: "thumbnail 5 of 7" },
  { t: 111.58, type: "click", x: 944, y: 1006, what: "thumbnail 4 of 7" },
  { t: 112.98, type: "click", x: 704, y: 1006, what: "thumbnail 1 of 7" },
  {
    t: 114.4,
    type: "hover",
    x: 960,
    y: 660,
    what: "cursor crossing photo upward",
  },
  {
    t: 114.9,
    type: "hover",
    x: 1221,
    y: 318,
    what: "'6 months' range button hover",
  },
  {
    t: 115.58,
    type: "click",
    x: 1221,
    y: 318,
    what: "'Showing: 6 months' range button",
  },
  {
    t: 117.15,
    type: "hover",
    x: 960,
    y: 660,
    what: "cursor crossing photo downward",
  },
  {
    t: 117.9,
    type: "click",
    x: 700,
    y: 1006,
    what: "leftmost visible thumbnail",
  },
  {
    t: 119.0,
    type: "click",
    x: 700,
    y: 1006,
    what: "same spot: next older thumbnail now under cursor",
  },
  { t: 120.15, type: "click", x: 700, y: 1006, what: "same spot again" },
  {
    t: 121.24,
    type: "click",
    x: 700,
    y: 1006,
    what: "same spot: very first thumbnail, photo 1 of 24",
  },
  {
    t: 122.75,
    type: "click",
    x: 632,
    y: 1004,
    what: "play button",
    hold: 0.4, // zoom out before the carousel speeds up at 123.5 s
  },
  {
    t: 123.7,
    type: "hover",
    x: 700,
    y: 1100,
    what: "cursor drifts off the pause button",
  },
  {
    t: 141.2,
    type: "hover",
    x: 880,
    y: 700,
    what: "cursor moving up across photo",
  },
  {
    t: 141.68,
    type: "hover",
    x: 892,
    y: 318,
    what: "cursor brushes '7 days' button on the way up",
  },
  { t: 142.08, type: "hover", x: 800, y: 134, what: "'Basil' bed tab hover" },
  { t: 142.72, type: "click", x: 800, y: 134, what: "'Basil 2' bed tab" },
  // stay zoomed out for the rest of the Beds page
  { t: 144.78, type: "hover", x: 937, y: 134, what: "'Lettuce' tab hover" },
  {
    t: 145.3,
    type: "click",
    noZoom: true,
    x: 937,
    y: 134,
    what: "'Lettuce 3' bed tab",
  },
  { t: 146.91, type: "hover", x: 1080, y: 134, what: "'Pepper' tab hover" },
  {
    t: 147.48,
    type: "click",
    noZoom: true,
    x: 1080,
    y: 134,
    what: "'Pepper 4' bed tab",
  },
  {
    t: 150.6,
    type: "hover",
    x: 670,
    y: 134,
    what: "cursor sweeps left along bed tabs",
  },
  {
    t: 151.1,
    type: "hover",
    x: 330,
    y: 140,
    what: "cursor sweeps left along bed tabs",
  },
  {
    t: 151.49,
    type: "hover",
    x: 120,
    y: 127,
    what: "cursor sweeps left along bed tabs",
  },
  {
    t: 152.33,
    type: "click",
    x: 140,
    y: 126,
    what: "sidebar Overview",
  },
  {
    // timed to the sidebar hover highlight: Beds 153.85, Sensors 153.97,
    // Drone 154.10, Schedule 154.16, Activity 154.23-154.32
    t: 153.78,
    type: "move",
    x: 140,
    y: 150,
    what: "sweeps down the sidebar, then out to the Pepper tile",
    path: [
      [153.78, 140, 150],
      [153.85, 142, 168],
      [153.97, 146, 210],
      [154.1, 150, 252],
      [154.16, 153, 293],
      [154.23, 157, 336],
      [154.33, 165, 358],
      [154.4, 185, 385],
      [154.66, 341, 560],
      [154.96, 632, 775],
    ],
  },
  {
    t: 155.94,
    type: "hover",
    x: 790,
    y: 1055,
    what: "'Water Bed 1' button hover",
  },
  { t: 156.58, type: "click", x: 790, y: 1055, what: "'Water Bed 1' button" },
  {
    t: 159.32,
    type: "hover",
    x: 1300,
    y: 1055,
    what: "cursor moves onto 'Waters when soil is dry",
  },
  {
    t: 161.15,
    type: "click",
    x: 1300,
    y: 1055,
    what: "schedule strip link -> Schedule page",
    breakAfter: true,
    hold: 0.35,
  },
  // head for the toggle as the camera zooms back in
  { t: 163.1, type: "hover", x: 642, y: 500, what: "approaching Quiet hours" },
  {
    t: 163.74,
    type: "click",
    x: 635,
    y: 494,
    what: "Quiet hours toggle ON",
    lead: 1.25,
  },
  {
    t: 164.95,
    type: "click",
    x: 635,
    y: 559,
    what: "Max runs a day toggle ON",
  },
  {
    t: 165.54,
    type: "hover",
    x: 918,
    y: 551,
    what: "max-runs stepper chevrons",
  },
  {
    t: 166.62,
    type: "click",
    x: 2256,
    y: 323,
    what: "Tomato auto watering toggle on",
  },
  {
    t: 167.59,
    type: "drag",
    x: 1628,
    y: 389,
    t2: 169.58,
    x2: 1628,
    y2: 389,
    what: "Tomato 'Run pump' slider: out to 22 s and back",
    step: true, // measured thumb centre on every recorded frame
    path: [
      [167.59, 1628.5, 388.6],
      [167.635, 1628.5, 388.4],
      [167.68, 1628.5, 388.5],
      [167.941, 1628.5, 388.5],
      [168.095, 1633.5, 388.5],
      [168.181, 1642.5, 388.5],
      [168.232, 1647.6, 388.5],
      [168.276, 1652.5, 388.6],
      [168.317, 1657.6, 388.7],
      [168.354, 1661.6, 388.7],
      [168.414, 1671.6, 388.7],
      [168.46, 1675.6, 388.7],
      [168.5, 1680.5, 388.6],
      [168.543, 1685.6, 388.7],
      [168.582, 1699.6, 388.7],
      [168.62, 1704.6, 388.6],
      [168.657, 1713.6, 388.7],
      [168.698, 1718.5, 388.7],
      [168.738, 1722.5, 388.7],
      [168.786, 1727.6, 388.7],
      [169.076, 1722.6, 388.6],
      [169.129, 1704.6, 388.7],
      [169.181, 1694.6, 388.7],
      [169.228, 1689.6, 388.7],
      [169.266, 1675.6, 388.7],
      [169.302, 1666.6, 388.7],
      [169.348, 1647.6, 388.6],
      [169.394, 1628.5, 388.6],
      [169.513, 1628.5, 388.6],
      [169.561, 1628.5, 388.6],
    ],
  },
  {
    t: 170.32,
    type: "click",
    x: 2256,
    y: 323,
    what: "Tomato Auto watering toggle OFF again",
  },
  {
    t: 171.03,
    type: "hover",
    x: 2201,
    y: 1347,
    what: "'Save schedule' button hover",
  },
  {
    t: 172.1,
    type: "click",
    x: 2201,
    y: 1347,
    what: "'Save schedule'",
    lead: 1.65, // pan down as the cursor sets off from the toggle (170.45 s)
    hold: 0.35, // leave as the cursor heads for the sidebar (172.4 s)
  },
  {
    t: 173.47,
    type: "hover",
    x: 341,
    y: 200,
    what: "cursor crosses sidebar rail heading left",
  },
  { t: 174.11, type: "hover", x: 140, y: 254, what: "sidebar hover: Drone" },
  { t: 174.43, type: "hover", x: 140, y: 212, what: "sidebar hover: Sensors" },
  {
    t: 175.13,
    type: "click",
    x: 140,
    y: 212,
    what: "sidebar Sensors -> Sensors page",
    breakAfter: true, // show the whole Sensors page before the tabs
  },
  // tab times are when the selection moves; the charts redraw ~1-1.5 s later
  // once their data loads
  { t: 177.13, type: "hover", x: 693, y: 126, what: "range tab '24 h' hover" },
  { t: 177.77, type: "click", x: 693, y: 126, what: "range tab '24 h'" },
  // stay zoomed out for the rest of the Sensors page
  {
    t: 179.56,
    type: "hover",
    x: 783,
    y: 126,
    what: "range tab '7 days' hover",
  },
  {
    t: 180.91,
    type: "click",
    noZoom: true,
    x: 783,
    y: 126,
    what: "range tab '7 days'",
  },
  {
    t: 183.19,
    type: "hover",
    x: 887,
    y: 126,
    what: "range tab '30 days' hover",
  },
  {
    t: 184.0,
    type: "click",
    noZoom: true,
    x: 887,
    y: 126,
    what: "range tab '30 days'",
  },
  { t: 187.11, type: "hover", x: 140, y: 340, what: "sidebar hover: Activity" },
  {
    t: 187.93,
    type: "click",
    hold: 0.8, // just a brief zoom in
    x: 140,
    y: 340,
    what: "sidebar Activity -> Activity page",
  },
  { t: 191.42, type: "click", x: 140, y: 1471, what: "sidebar Settings" },
  {
    t: 195.03,
    type: "hover",
    x: 140,
    y: 126,
    what: "sweeps up the sidebar to Overview",
  },
  {
    t: 195.63,
    type: "click",
    x: 140,
    y: 126,
    what: "sidebar Overview -> Overview page",
  },
  {
    t: 196.9,
    type: "click",
    x: 180,
    y: 52,
    what: "garden switcher opens 'Gardens' dropdown",
  },
  {
    t: 197.66,
    type: "click",
    x: 180,
    y: 52,
    what: "closes the Gardens dropdown",
  },
  {
    t: 198.4,
    type: "hover",
    x: 700,
    y: 330,
    what: "cursor leaves the garden switcher",
  },
  {
    t: 199.78,
    type: "click",
    x: 2467,
    y: 42,
    what: "theme switch to light",
    hold: 0.6, // then stay zoomed out to the end
  },
  {
    t: 201.87,
    type: "click",
    noZoom: true,
    x: 2467,
    y: 42,
    what: "theme switch back to dark",
  },
];
