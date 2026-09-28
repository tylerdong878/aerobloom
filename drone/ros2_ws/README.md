# drone/ros2_ws/

ROS 2 workspace for the Inspector. Targets **ROS 2 Jazzy** (Ubuntu 24.04, Python 3.12).

## Packages

| Package | Build type | What it holds |
| --- | --- | --- |
| `aerobloom_interfaces` | `ament_cmake` | Custom `.msg`/`.srv` definitions. No implementation deps, so everything can depend on it. |
| `aerobloom_drone` | `ament_python` | Nodes that talk to the Tello. The only package importing `djitellopy`. |
| `aerobloom_bridge` | `ament_python` | The single boundary to the dashboard and the ESP32. Nothing else leaves the ROS graph. |
| `aerobloom_bringup` | `ament_python` | Launch files and params. Look here to see what runs together. |

`aerobloom_interfaces` is `ament_cmake` because `rosidl` message generation requires
CMake even in an otherwise all-Python workspace.

## Build

```bash
source /opt/ros/jazzy/setup.bash
cd drone/ros2_ws
rosdep install --from-paths src --ignore-src -r -y   # first time only
colcon build --symlink-install
source install/setup.bash
```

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

Check it from another sourced shell:

```bash
ros2 topic list
ros2 topic echo /camera_feed_publisher
```

## Python version

Jazzy's `rclpy` is a compiled extension built against the system Python (3.12 on
Ubuntu 24.04). Do not run these nodes from a virtualenv built on another Python, and
do not reuse the `app/backend` environment — that one pins Python 3.14 and cannot
import `rclpy` at all. If you need a venv here, create it with
`--system-site-packages` so `/opt/ros/jazzy` stays importable.

Install `djitellopy` for the same interpreter ROS uses, not into a separate venv.
