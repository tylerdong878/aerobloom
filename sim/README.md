# sim/

Fake Tello for testing drone code without hardware. `sim.SimTello` has the same methods
the drone scripts use from `djitellopy.Tello`, and its camera shows a 3D garden.

It's not a physics simulation: the drone has inertia and bumps into solid objects, but
that's it. Like the real Tello, it lands itself on low battery or after 15 s with no
commands.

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
(`TELLO_SIM_RENDER=basic` forces it). Renders at 1440x1080; `TELLO_SIM_RES=1920x1440` is
sharper but drops to about 17 fps while recording.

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
| `B` | Front / bottom camera (grey 320x240, like the real one) |
| `C` | First person / chase cam (sim only) |
| `-` / `=` | Field of view (sim only) |
| `R` | Reset to the pad (sim only) |
| `Esc` | Land and quit |
| `Backspace` | Emergency stop |

## Layout

```
src/sim/tello.py       SimTello and physics
src/sim/world.py       the garden
src/sim/render_gl.py   GPU renderer
src/sim/render_cv.py   fallback renderer
src/sim/hud.py         on-screen text and minimap
```
