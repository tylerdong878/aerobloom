# sim/

Fake Tello for testing drone code without hardware. `sim.SimTello` has the same methods
the drone scripts use from `djitellopy.Tello`, and its camera shows a 3D garden.

It's not a physics simulation: the drone has inertia and bumps into solid objects, but
that's it. Like the real Tello, it lands itself on low battery or after 15 s with no
commands. It also reports the same sensor state (height, ToF, barometer, attitude,
speed, acceleration, temperature) through `get_current_state()` and the `get_*` methods.

## The whole system on the sim

Everything AeroBloom does runs on the sim garden with no hardware: five raised beds, each
with a simulated Caretaker (sensors and a pump), and the drone flying the real ROS stack
to inspect them. The dashboard is the real one, on its Simulation garden.

| Part | On the sim |
|---|---|
| Sensors | Each bed's Caretaker sends air temperature, humidity, pressure, light (the AS7341 channels) and soil moisture like the ESP32s, plus light in lux |
| Watering | Automatic when a bed's soil is dry (smart) or at set times (fixed), within quiet hours and runs a day; by hand from the dashboard |
| Alerts | Dry soil, failed or skipped flights, all in the dashboard's history |
| Drone | Flies itself to a bed, checks its AprilTag, takes 5 photos, flies home and lands; by hand, from the dashboard, or on the schedule |
| Processing | Every photo goes through SAM 3: plant outlines, a count, and the analyses for the bed's plant type (canopy, leaf colour, ripeness), on the bed's inspections |
| Garden | Its clock, seasons and weather, set in the sim; the cameras and sensors follow them |

What it doesn't do yet is at the end of this section.

### Running it

Once, inside the `ros2-jazzy` box, build the drone workspace and let ROS's Python render
on the GPU:

```bash
cd ~/Documents/GitHub/aerobloom/drone/ros2_ws
source /opt/ros/jazzy/setup.bash
colcon build --symlink-install
pip install --user --break-system-packages moderngl
```

Once, with the database running (`app/README.md`), make the dashboard's Simulation garden
and the sim's device tokens (sign up on the dashboard first, or use the local seed's
`owner@aerobloom.local`):

```bash
cd app/backend && uv run seed_sim_garden.py owner@aerobloom.local
```

It writes `sim/garden.json`, which the sim reads for its tokens and the beds' ids. Then
three terminals:

```bash
# 1. backend (normal terminal)
cd app/backend
uv run fastapi dev main.py

# 2. dashboard (normal terminal), then open http://localhost:3000
cd app/frontend
pnpm dev

# 3. the sim drone and the sim garden (inside the box)
cd ~/Documents/GitHub/aerobloom/drone/ros2_ws
source /opt/ros/jazzy/setup.bash && source install/setup.bash
ros2 launch aerobloom_sim sim.launch.py
```

Two windows open with the launch:

- **RViz**: the map, the planned path, the drone 3x life size and its camera. Publish
  Point and 2D Goal Pose send it places.
- **The sim window**: the drone from behind in the garden with the minimap, and its camera
  inset (`C` swaps them). It flies the drone like `keyboard_teleop`, same keys (`H` lists
  them; don't run both), and runs the garden. Click it first so it gets the keys.

The dashboard shows a Simulation badge, the five sim beds with their Caretakers' readings,
the live drone camera, watering, the schedule and the history.

### The garden's settings

The garden's settings live in the simulation, never in the dashboard: the dashboard only
gets what the sensors read, like with the real garden. The sim window's Garden panel (top
left, `G` hides it) shows the garden now and the key for each setting:

| Setting | Keys | |
|---|---|---|
| Time | `F1`-`F4`, `K` | jump to spring, summer, autumn or winter (mid month, 8:00); skip ahead 3 hours |
| Speed | `[` `]` | paused, real time, 1 h a minute, 1 day a minute, 1 year an hour |
| Weather | `N` | normal, rainy, drought, heatwave |
| Air | `-` `=` | colder or warmer, -10 to +10 °C |

It also shows the sun, rain or snow, snow on the ground, how wet the ground is and every
bed's soil moisture. The same settings from a terminal:

```bash
ros2 param set /garden weather rainy        # normal, rainy, drought, heatwave
ros2 param set /garden speed 1440           # simulated s per real s: 0 pauses, 8760 a year an hour
ros2 param set /garden temp_offset_c -6
ros2 topic pub --once /garden/jump std_msgs/String "{data: winter}"   # or "+3h"
```

The weather follows a Boston-like year. Soil dries faster in heat, sun and dry air; rain
and melting snow wet it. Below 0.5 °C rain falls as snow, which lies until warm air, sun
or rain melts it. The garden starts at the real date and time, running at 1 h a minute.

### What the cameras show

Both cameras (the drone's and the chase cam) draw the garden as it is:

- **Time of day**: the sun moves with the garden's clock, low and orange at sunrise and
  sunset. At night there's only moonlight and stars, and the camera's auto exposure turns
  the picture grainy.
- **Seasons**: spring seedlings and budding trees; summer flowers and tomatoes; autumn
  leaves turning yellow, orange and red, falling and lying under the trees, crops
  yellowing and grass gone straw coloured; bare limbs and empty beds in winter.
- **Weather**: overcast skies, rain streaks and haze, the ground and paths dark and wet
  with puddles after rain, falling snow, and snow on everything that faces up (patchy
  while it's thin).
- **Soil**: plants in a bed that has dried out (below about 20 %) droop and turn brown;
  water it and they recover.

The drone reads its AprilTags in all of it, night and snow included. What SAM 3 finds
follows the garden: full beds in summer, fewer plants in autumn, almost none in winter
(those photos are skipped as "no plants"), and little at night. Inspect in daylight: `F2`
or `K`.

### Sending the drone

Each bed has an AprilTag sign at its front edge; `aerobloom_sim/config/tag_roles.yaml`
links them to the dashboard's beds:

| Bed | Crop | Tag | Plant |
|---|---|---|---|
| 1 | flowers | 20 | `plant_1` |
| 2 | tomatoes | 21 | `plant_2` |
| 3 | lettuce | 22 | `plant_3` |
| 4 | tomatoes | 23 | `plant_4` |
| 5 | lettuce | 24 | `plant_5` |

The dashboard calls each bed by its id, which `seed_sim_garden.py` prints: on a fresh
local seed, beds 1-5 here are Bed 6 to Bed 10 there.

An inspection takes off from the pad, flies to the bed's tag, checks it is the right one,
lines up on it, takes 5 photos (head on and from the corners of a 40 cm square), flies
home and lands, in about a minute and a half. Each photo uploads to that bed as soon as
it's taken, where SAM 3 outlines the plants. Four ways to start one:

- **Dashboard**: "Fly to Bed N and inspect" on a bed. The drone camera card shows the
  flight's progress; "Stop the flight" stops it and the drone hovers where it is for
  teleop (`L` in the sim window lands it).
- **Schedule**: the dashboard's inspection flights fly at their times by the backend's
  real clock (the sim garden's clock doesn't move them). A flight inspects every bed
  (`all`) or only the ones marked Watch or Needs water (`flagged`), one after another,
  each landing before the next. One that can't go (the drone isn't connected or is
  already flying, or nothing is flagged) is skipped and noted in the history. See
  "Scheduled flights" in `app/backend/README.md`.
- **ROS**: `ros2 action send_goal --feedback /inspect_plant aerobloom_interfaces/action/InspectPlant "{plant_id: plant_3}"`.
  Its photos still go to bed 3.
- **By hand**: fly with the sim window's keys or click a goal in RViz. `P` saves a photo
  to `media/` where you launched (`drone/ros2_ws/media/`); those don't go to the
  dashboard.

The drone takes one flight at a time: a second request while it's flying gets "already
inspecting". Photos and videos go to `drone/ros2_ws/media/sim_inspections/`, apart from
the real drone's.

### Sensors and watering

Every bed's Caretaker (`caretaker_bed_1` to `_5`) posts a reading every 2 s, so the
dashboard's bed cards, the Sensors page and the watering all run on them. Beds 1-4
water themselves when their soil drops below 30 % (the schedule's smart mode, with its
quiet hours and runs a day, by the garden's clock); bed 5 doesn't, so it dries out, turns
red, alerts "Soil dry", and its Water button runs its pump. Every run, alert and flight
goes in the history.

### Things to try

- **Inspect a bed**: "Fly to Bed N and inspect" on bed 3, then look at its photos and
  outlines.
- **A dry spell**: weather drought, speed 1 day a minute. Bed 5 dries out and its plants
  droop and brown in the camera, while beds 1-4 water themselves.
- **Rain and snow**: `F4`, `N` until rainy, then `-` a few times: snow falls and covers
  the garden. `F2` brings summer back.
- **A scheduled tour**: add an inspection flight a minute or two ahead in the dashboard's
  schedule, scope flagged, and give a bed a high threshold (say 60 %) so it's flagged.
  The drone takes off on its own at that time and inspects only the flagged beds.
- **A year in an hour**: speed 1 year an hour and watch the seasons go by.

### Options and data

`sim.launch.py` options: `rviz:=false`, `window:=false`, `dashboard:=false`, `garden:=false`,
`backend:=http://<address>:8000`. Sim data lives in the dashboard's Simulation garden,
apart from the real ones; delete that garden (or `supabase db reset` locally) to start
over, then run `seed_sim_garden.py` again. The garden alone,
without ROS (standard library only), with its settings as flags:
`python3 -m sim.caretaker --weather rainy --season winter --speed 1440` from `sim/src`.

### What's real, what's simulated, what's missing

The drone code (tag detector, navigator, inspector, recorder, uploader, dashboard bridge),
the backend, SAM 3 and the dashboard are the real ones. The sim stands in for:

- **the Tello**: its camera, state and commands (`tello.py`);
- **VSLAM**: the sim drone knows where it is exactly. `sim_vslam.launch.py` runs the real
  VSLAM on the sim camera instead (`localize:=true` for `navigation.launch.py`), with the
  sim Tello's speeds and compass erring like a real one's ("Simulator" in
  `drone/ros2_ws/README.md`);
- **the Caretaker ESP32s**: `caretaker.py` speaks the same HTTP as `monitoring/firmware`,
  but its pumps run only when the backend says, not on their own when it's down.

Not there yet, on the sim or the real system:

- **Disease**: nothing detects it. Every plant type gets canopy area and leaf colour;
  tomatoes, strawberries and peppers also get ripeness, and cucumbers, zucchini and beans
  a fruit count (`processing/README.md`).
- **Notifications**: alerts are only in the dashboard's history; nothing goes to a phone
  or email.
- **Soil nutrients**: no nutrient sensor, real or simulated.

## Setup

Installed with the drone env (see `drone/README.md`):

- **Linux:** in the `ros2-jazzy` distrobox, `cd drone && bash setup_box.sh`
- **Windows / Mac:** `cd drone && uv sync`

## Running

Set `TELLO_SIM` to run any drone script against the sim: `1` for chase cam, `fpv` for
first person.

```bash
TELLO_SIM=1 python scripts/fly_fullcontrol_drone.py        # Linux, in the box with .venv-ros active
TELLO_SIM=1 uv run scripts/fly_fullcontrol_drone.py        # Mac
$env:TELLO_SIM=1; uv run scripts/fly_fullcontrol_drone.py  # Windows PowerShell
```

Uses the GPU if it can and falls back to a basic renderer otherwise
(`TELLO_SIM_RENDER=basic` forces it). Renders at 1440x1080 in a separate process; the window runs at
about 55 fps on an RTX 4080 or Intel Arc iGPU, a bit less while recording.
`TELLO_SIM_RES=1920x1440` is sharper but drops to about 25 fps.
`TELLO_SIM_FOV` sets the horizontal field of view (default 70) and `TELLO_SIM_HUD=0` leaves
the text and minimap off the frames. `TELLO_SIM_ODOM_ERROR=1` makes the reported speeds and
yaw err like a real Tello's (default 0, exact). On its own like this the garden is always a
clear summer day; the seasons, weather and time of day come from the garden node (above).

Each raised bed has an AprilTag sign (36h11, tags 20-24) the drone's tag detector reads,
so the ROS stack can fly the sim and inspect plants: see "Simulator" in
`drone/ros2_ws/README.md`. `python -m sim.export_map <folder>` writes the garden as a drone
map (obstacles, tag poses, a `home` waypoint).

## Controls

Click the window first. `H`, `Tab` or the tab on the left edge shows the controls.

| Key | Action |
|---|---|
| `T` / `L` | Take off / land |
| `W` `A` `S` `D` | Move |
| `↑` / `↓` | Up / down |
| `←` / `→` | Rotate |
| `1` `2` `3` | Speed |
| `P` / `V` | Photo / start-stop video (saved to `drone/media/`) |
| `B` | Front / bottom camera (grey 320x240, like the Tello EDU's) |
| `I` / `G` | Show sensors / log them to CSV |
| `C` | First person / chase cam (sim only) |
| `-` / `=` | Field of view (sim only) |
| `R` | Reset to the pad (sim only) |
| `Esc` | Land and quit |
| `Backspace` | Emergency stop |

## Layout

```
src/sim/tello.py          SimTello, physics and sensors
src/sim/world.py          the garden
src/sim/render_worker.py  render process (frames via shared memory)
src/sim/render_gl.py      GPU renderer
src/sim/render_cv.py      fallback renderer
src/sim/hud.py            on-screen text and minimap
src/sim/export_map.py     the garden as a drone map folder
src/sim/caretaker.py      the simulated garden: clock, weather, snow, Caretakers (soil, pumps)
src/sim/seasons.py        the sun's position and how the plants look through the year
```
