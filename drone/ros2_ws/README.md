# drone/ros2_ws/

ROS 2 workspace for the Inspector. Targets **ROS 2 Jazzy** (Ubuntu 24.04, Python 3.12).

## Packages

| Package | Build type | What it holds |
| --- | --- | --- |
| `aerobloom_interfaces` | `ament_cmake` | Custom `.msg`/`.srv` definitions. No implementation deps, so everything can depend on it. |
| `aerobloom_drone` | `ament_python` | Nodes that talk to the Tello. The only package importing `djitellopy`. |
| `aerobloom_perception` | `ament_python` | Off-board vision on the camera stream: metric depth for VSLAM. Runs on the ground station. |
| `aerobloom_navigation` | `ament_python` | 3D path planning on the VSLAM map and a tracker that flies the Tello along it. |
| `aerobloom_bridge` | `ament_python` | The single boundary to the dashboard and the ESP32. Nothing else leaves the ROS graph. |
| `aerobloom_bringup` | `ament_python` | Launch files and params. Look here to see what runs together. |

`aerobloom_interfaces` is `ament_cmake` because `rosidl` message generation requires
CMake even in an otherwise all-Python workspace.

## Build

```bash
source /opt/ros/jazzy/setup.bash
cd drone/ros2_ws
rosdep install --from-paths src --ignore-src -r -y   # first time only
sudo apt install python3-av                          # first time only, no rosdep key
pip install --user --break-system-packages --no-deps djitellopy==2.5.0   # first time only
colcon build --symlink-install
source install/setup.bash
```

`djitellopy` has no rosdep key, so it's installed with pip. `--no-deps` stops it from
pulling the `opencv-python` wheel, which would shadow the apt OpenCV that ROS uses.

`--symlink-install` means edits to Python nodes take effect without rebuilding.
You still need to rebuild after touching `package.xml`, `setup.py`, or anything in
`aerobloom_interfaces`.

Re-`source install/setup.bash` in every new shell.

## Run

```bash
ros2 run aerobloom_drone camera_feed_publisher
# or
ros2 launch aerobloom_bringup camera_feed.launch.py
```

Requires being on the Tello's WiFi. If NetworkManager hops back to another network the
node stays up but frames stop.

Check it from another sourced shell:

```bash
ros2 topic list
ros2 topic echo --qos-reliability best_effort --field header /camera/image_raw/compressed
```

View the feed in RViz with `rviz2 -d drone_camera_feed.rviz`. If you set it up by hand, use
an Image display (not Camera, which needs TF and `camera_info`) with Reliability Policy set
to Best Effort, or no frames will arrive.

## Teleop

With the camera node running, in another sourced shell:

```bash
ros2 run aerobloom_drone keyboard_teleop
```

Keys only register while its small window has focus; it lists the controls (same as
`fly_fullcontrol_drone.py`). It publishes `cmd_vel` and `tello/command`, and
`camera_feed_publisher` flies the drone, since only one process can hold the Tello
connection. Closing the window lands; if teleop dies mid-flight the drone hovers and the
Tello auto-lands after 15 s. Photos and videos are saved to `media/` from the camera
topic.

## VSLAM

RTAB-Map with a monocular metric-depth network: `depth_estimator` runs Depth-Anything-V2
(metric) on each front camera frame and publishes it as an RGB-D camera, RTAB-Map does
odometry, mapping and loop closure, and RViz shows the map cloud and trajectory.

One-time setup, inside the box, while on a network with internet:

```bash
sudo apt install ros-jazzy-rtabmap-ros ros-jazzy-camera-calibration
echo "numpy==1.26.4" > /tmp/numpy-pin.txt
pip install --user --break-system-packages -c /tmp/numpy-pin.txt torch transformers
pip uninstall -y --break-system-packages setuptools   # torch pulls a setuptools that breaks colcon --symlink-install
python3 -c "from transformers import AutoModelForDepthEstimation as M; [M.from_pretrained(f'depth-anything/Depth-Anything-V2-Metric-{v}-Small-hf') for v in ('Indoor', 'Outdoor')]"
```

The numpy pin keeps the apt numpy that ROS's OpenCV and cv_bridge are built against. The
last line caches the models (~190 MB), since the Tello's WiFi has no internet.

Run (on the Tello's WiFi), then fly with `keyboard_teleop` in another shell:

```bash
ros2 launch aerobloom_bringup vslam.launch.py map:=lab
ros2 launch aerobloom_bringup vslam.launch.py map:=garden model:=depth-anything/Depth-Anything-V2-Metric-Outdoor-Small-hf
```

- Uses the GPU automatically if CUDA works in the box (`python3 -c "import torch; print(torch.cuda.is_available())"`),
  otherwise CPU at about 5 fps, which means flying slowly and turning gently.
- Odometry resets itself when it loses track; flying back over a mapped area lets loop
  closure join the pieces. `rtabmap_viz:=true` opens RTAB-Map's own GUI.

### Maps

Each map lives in `maps/<name>/` (default name `scratch`). Launching with the same `map:=`
continues it; `fresh_map:=true` starts it over. After landing, stop the launch (RTAB-Map
finishes writing the database on shutdown), then export it for navigation:

```bash
ros2 run aerobloom_perception export_map lab
```

| File | What it is |
| --- | --- |
| `rtabmap.db` | RTAB-Map's full database. Reload it in localization mode to fly on this map. Not committed (too large); share it separately or with Git LFS. |
| `map.yaml`, `map.pgm` | 2D occupancy grid, loads in Nav2's `map_server` |
| `map_octomap.bt` | 3D OctoMap, for 3D path planning |
| `map_cloud.ply` | Coloured point cloud, for viewing |

### Navigation

Navigate on a saved map without mapping:

```bash
ros2 launch aerobloom_bringup navigation.launch.py map:=lab
```

It runs the same camera, depth and RTAB-Map pipeline (that is how the drone knows where it
is), but RTAB-Map only localizes: the map is not changed. It refuses to start if the map
does not exist. Take off with `keyboard_teleop` facing something you mapped, wait for the
drone to appear on the map in RViz, then click **2D Goal Pose**: the drone keeps its
current altitude, or publish a goal with a height:

```bash
ros2 topic pub --once /goal_pose geometry_msgs/msg/PoseStamped \
  "{header: {frame_id: map}, pose: {position: {x: 2.0, y: 1.0, z: 1.2}, orientation: {w: 1.0}}}"
```

`vslam.launch.py` runs the navigator too, so goals also work while mapping.

How it works (`aerobloom_navigation/planner.py`): RTAB-Map's OctoMap occupied voxels
become a distance field (distance to the nearest obstacle), A* searches it in 3D keeping
`safety_radius` (0.4 m) of clearance and preferring the middle of free space, and the path
is shortcut where line of sight allows. The tracker follows it with velocity commands,
turning before it moves so the camera faces where it is going, and compensates for VSLAM's
pose latency. It replans if the map update blocks the path or the drone drifts off it.

The Tello only takes velocity sticks, so there is no minimum-snap trajectory optimization
here; its own controller handles attitude and thrust.

Safety:
- Teleop shows `AUTO` while the navigator flies. Any movement key cancels the goal and
  gives you control back, as do `L`, `Backspace` and `Esc`.
- If VSLAM stops tracking the drone hovers, and gives up the goal after 8 s.
- The map has no free-space layer, so anything not seen as occupied counts as free.
  Planning stays inside the mapped area, but fly goals only through space the camera has
  actually seen.

Tune with `--ros-args -p name:=value` on the navigator (`max_speed`, `safety_radius`,
`min_altitude`/`max_altitude`, `resolution`); defaults are at the top of `navigator.py`.

### Camera calibration

`aerobloom_bringup/config/tello_camera.yaml` holds approximate intrinsics from another
project. Depth scale and the map's accuracy depend on them, so calibrate our Tello once
with a printed checkerboard (`--size` counts inner corners, `--square` is in metres):

```bash
ros2 launch aerobloom_bringup camera_feed.launch.py publish_raw:=true
ros2 run camera_calibration cameracalibrator --size 8x6 --square 0.025 --no-service-check \
  --ros-args -r image:=/camera/image_raw
```

Move the board around until Calibrate lights up, press it, then Save. Copy `ost.yaml`
out of `/tmp/calibrationdata.tar.gz` over `config/tello_camera.yaml` and rebuild.

## Python version

Jazzy's `rclpy` is a compiled extension built against the system Python (3.12 on
Ubuntu 24.04). Do not run these nodes from a virtualenv built on another Python, and
do not reuse the `app/backend` environment — that one pins Python 3.14 and cannot
import `rclpy` at all. If you need a venv here, create it with
`--system-site-packages` so `/opt/ros/jazzy` stays importable.

Install `djitellopy` for the same interpreter ROS uses, not into a separate venv.
