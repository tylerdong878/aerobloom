# drone/

Flight control, perception, and ground station. Everything that talks to the Tello.

## The flight stack

The drone's autonomy is the ROS 2 workspace in [`ros2_ws/`](ros2_ws/README.md): localizing
on a saved map, 3D path planning, AprilTag detection, plant inspection, and the bridge to
the dashboard. Start there to fly the drone on its own. It uses the setup below.

The scripts further down came first. They fly the Tello by hand or from simple scripts,
without ROS, and are still handy for checking the drone, its camera and its sensors.

## Setup

Everything runs inside an Ubuntu 24.04 distrobox with ROS 2 Jazzy (ROS needs Ubuntu's Python 3.12).

One-time, on the host:

```bash
distrobox create --name ros2-jazzy --image docker.io/library/ubuntu:24.04 --nvidia
```

Then install ROS 2 Jazzy in the box ([instructions](https://docs.ros.org/en/jazzy/Installation/Ubuntu-Install-Debs.html), `ros-jazzy-desktop` + `ros-dev-tools`), and set up the Python env:

```bash
distrobox enter ros2-jazzy
cd ~/Documents/GitHub/aerobloom/drone   # or wherever the repo is
bash setup_box.sh
```

## Running

Connect to the Tello's Wi-Fi (`TELLO-XXXXXX`) first, then:

```bash
distrobox enter ros2-jazzy
cd ~/Documents/GitHub/aerobloom/drone
source .venv-ros/bin/activate
python scripts/fly_fullcontrol_drone.py
```

| Script | What it does |
|---|---|
| `scripts/camera_feed.py` | Live camera, no takeoff. `q` to quit |
| `scripts/sensor_feed.py` | Live sensor readout in the terminal, no takeoff. `--csv` also logs to `media/`. Ctrl+C to quit |
| `scripts/hover.py` | Takeoff, hover 5s, land |
| `scripts/hover_camera.py` | Takeoff and hover with camera until `q`, then land |
| `scripts/fly_fullcontrol_drone.py` | Keyboard control with photo and video (saved to `media/`), `B` swaps front and bottom camera (sim and Tello EDU only), `I` shows sensors, `G` logs them to CSV. `H` shows the controls. Box or Windows only: pip's OpenCV hangs on Fedora |
| `scripts/fly.py` | Keyboard control, pygame window: `T` takeoff, `L` land, `WASD` move, arrows up/down/rotate, `Esc` land + quit, `Backspace` emergency motor stop |
| `main.py` | The very first test: camera window, takes off, `WASD`/`QE`/`RF` move or turn in 30 cm or 30° steps, `Esc` lands |

## Simulator

The fake Tello in [`../sim`](../sim) (simple 3D world) lets any script run without the drone:

```bash
TELLO_SIM=1 python scripts/fly_fullcontrol_drone.py     # chase camera
TELLO_SIM=fpv python scripts/fly_fullcontrol_drone.py   # first person, like the Tello camera
```

The drone has inertia, bumps into solid objects and reports the same sensor data as the real Tello, but it's not a full physics simulation; it's for testing controls and code.

## Without the box (Windows / Mac)

The scripts don't need ROS, so they run anywhere with [uv](https://docs.astral.sh/uv/):

```bash
cd drone
uv sync
uv run scripts/fly.py
```

ROS itself needs Ubuntu 24.04: use this distrobox on Linux, or WSL2 (Ubuntu 24.04) on Windows.

## Notes

- Don't `pip install opencv-python` or `numpy` into `.venv-ros`. The apt versions are what ROS is built against.
- If you get `Address already in use`, an old script is still running: `pkill -f "python scripts/"` (not while flying: it skips the auto-land).
