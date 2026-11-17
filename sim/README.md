# sim/

Fake Tello for testing drone code without hardware. `sim.SimTello` has the same methods
the drone scripts use from `djitellopy.Tello`, and its camera shows a 3D garden.

It's not a physics simulation: the drone has inertia and bumps into solid objects, but
that's it. Like the real Tello, it lands itself on low battery or after 15 s with no
commands. It also reports the same sensor state (height, ToF, barometer, attitude,
speed, acceleration, temperature) through `get_current_state()` and the `get_*` methods.

## The whole system on the sim

The drone, the dashboard and the Caretakers can all run on the sim garden, with no
hardware: the drone flies itself to a bed and photographs it, the beds' soil dries with
simulated weather and gets watered, and the dashboard shows and controls all of it.

Once, inside the `ros2-jazzy` box, build the drone workspace and let ROS's Python render
on the GPU:

```bash
cd ~/Documents/GitHub/aerobloom/drone/ros2_ws
source /opt/ros/jazzy/setup.bash
colcon build --symlink-install
pip install --user --break-system-packages moderngl
```

Then three terminals:

```bash
# 1. backend, in sim mode (normal terminal)
cd app/backend
AEROBLOOM_SIM=1 uv run fastapi dev main.py

# 2. dashboard (normal terminal), then open http://localhost:3000
cd app/frontend
pnpm dev

# 3. the sim drone and the sim Caretakers (inside the box)
cd ~/Documents/GitHub/aerobloom/drone/ros2_ws
source /opt/ros/jazzy/setup.bash && source install/setup.bash
ros2 launch aerobloom_sim sim.launch.py
```

Two windows open with the launch: RViz (the map, planned path, the drone 3x life size and
its camera; Publish Point and 2D Goal Pose send it places) and the sim window (the drone
from behind in the garden with the minimap, its camera inset, `C` swaps them). The sim
window flies it like `keyboard_teleop`, same keys (`H` lists them; don't run both), and
changes the garden: `[` `]` time speed, `F1`-`F4` seasons, `N` weather, `-` `=`
temperature. The dashboard shows a Simulation badge, the five sim beds, the sim drone's
camera and a Simulated garden panel. Things to try:

- **Fly to Bed N and inspect**: the drone takes off, flies to the bed's tag, takes five
  photos, flies home and lands; the photos show up on the bed with SAM 3's outlines.
- **Simulated garden panel**: speed time up (up to a year an hour), jump to a season, pick
  the weather (heatwave, drought, rain) or shift the temperature. The soil dries faster
  in heat and sun; rain wets it.
- **Watering**: beds 1-4 water themselves when their soil drops below 30% (the schedule's
  smart mode, with its quiet hours and runs a day); bed 5 doesn't, so it turns red and
  "Water Bed 5" runs its pump. Every run, dry alert and flight goes in the history.

`sim.launch.py` options: `rviz:=false`, `window:=false`, `dashboard:=false`, `caretaker:=false`,
`backend:=http://<address>:8000`. Sim data lives in `app/backend/sim.db` and
`media-sim/`, apart from the real garden's; delete both to start over. The Caretakers
alone, without ROS: `python3 -m sim.caretaker` from `sim/src` (standard library only).

What's real and what's simulated: the drone code (tag detector, navigator, inspector,
recorder, uploader, bridge), backend and dashboard are the real ones. The sim stands in
for the Tello, for VSLAM (it publishes the true pose; see `sim_vslam.launch.py` to run the
real VSLAM instead) and for the Caretaker ESP32s (`caretaker.py`, which speaks the same
HTTP as `monitoring/firmware`). The drone camera's lighting doesn't follow the simulated
time of day.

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
the text and minimap off the frames.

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
src/sim/caretaker.py      simulated Caretakers: weather, soil, pumps, posted to the backend
```
