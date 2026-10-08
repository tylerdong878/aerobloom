# sim/

Flight simulator and mock drone interface. Test scaffolding — nothing here touches
real hardware.

`sim.SimTello` is a fake Tello with the same methods the drone scripts use from
`djitellopy.Tello` (`takeoff`, `land`, `send_rc_control`, `move_*`, `get_frame_read`, ...).
Its "camera" is a simple 3D world drawn with OpenCV: ground grid, a few boxes to fly
around, a landing pad, and a minimap. No collisions or real physics; it's for testing
controls and code.

## Running

The drone scripts switch to the sim with `TELLO_SIM` (see `drone/README.md` for setup):

```bash
cd drone
TELLO_SIM=1 python scripts/fly_cv.py     # chase camera
TELLO_SIM=fpv python scripts/fly_cv.py   # first person, like the Tello camera
```

`drone/` installs this folder as an editable dev dependency, so edits here apply
immediately.

## Layout

```
src/sim/tello.py   SimTello, physics, 3D renderer
```
