# drone/ros2_ws/

ROS 2 workspace for the Inspector. Targets **ROS 2 Jazzy** (Ubuntu 24.04, Python 3.12).

## Packages

| Package | Build type | What it holds |
| --- | --- | --- |
| `aerobloom_interfaces` | `ament_cmake` | Custom `.msg`/`.srv` definitions. No implementation deps, so everything can depend on it. |
| `aerobloom_drone` | `ament_python` | Nodes that talk to the Tello. The only package importing `djitellopy`. |
| `aerobloom_perception` | `ament_python` | Off-board vision on the camera stream: metric depth for VSLAM, AprilTag detection. Runs on the ground station. |
| `aerobloom_navigation` | `ament_python` | 3D path planning on the VSLAM map and a tracker that flies the Tello along it. |
| `aerobloom_bridge` | `ament_python` | The single boundary to the dashboard and the ESP32. Nothing else leaves the ROS graph. |
| `aerobloom_bringup` | `ament_python` | Launch files and params. Look here to see what runs together. |
| `aerobloom_sim` | `ament_python` | The stack on the simulator in `sim/`, no Tello. Test scaffolding: nothing else imports it. |

`aerobloom_interfaces` is `ament_cmake` because `rosidl` message generation requires
CMake even in an otherwise all-Python workspace.

## Build

```bash
source /opt/ros/jazzy/setup.bash
cd drone/ros2_ws
bash ../setup_box.sh                                 # djitellopy, av, pip for the nodes
rosdep install --from-paths src --ignore-src -r -y
colcon build --symlink-install
source install/setup.bash
```

Run all four the first time, and again after pulling changes to `setup_box.sh` or a
`package.xml` (new dependencies, e.g. `python3-requests` for `video_uploader`). They skip
what's already installed.

The nodes run with the system `/usr/bin/python3`, not `.venv-ros`, so `setup_box.sh`
installs `djitellopy` for the system Python too. It has no rosdep key, so it's installed
with pip, and `--no-deps` stops it from pulling the `opencv-python` wheel, which would
shadow the apt OpenCV that ROS uses.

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

### Dashboard

The camera launch also starts `aerobloom_bridge`'s `dashboard_bridge`, which streams the
camera and battery to the web dashboard's backend (`app/backend`) over a WebSocket. It
runs in `vslam.launch.py` and `navigation.launch.py` too, since they include the camera
launch. Without a backend it just retries quietly. On its own:
`ros2 run aerobloom_bridge dashboard_bridge`.

The backend only takes the stream and the inspection photos from a paired drone. Get the
drone's token once, in `app/backend`: `uv run issue_device_token.py <garden_id>
ground-station --kind drone` (the local seed's is `abd_local_drone`). Then export it in the
shell you launch from, or in `~/.bashrc`:

```bash
export AEROBLOOM_DEVICE_TOKEN=abd_...
```

Without it both nodes warn at startup, and the backend refuses them (403 on the stream,
401 on uploads).

The Tello's WiFi reaches nothing else, so run the backend on the same laptop (the
default, `localhost:8000`), or give the laptop a second network adapter and pass
`backend:=http://<address>:8000`. `dashboard:=false` leaves the bridge out.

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

Each map lives in `maps/<name>/` (default `scratch`), which is not in git: maps are per-site
and large. To let someone else fly a map, share its `rtabmap.db` (Drive, etc.).

Launching with the same `map:=` continues that map. `fresh_map:=true` **deletes** it and
starts over, so use a new name for a new map instead. After landing, stop the launch
(RTAB-Map finishes writing the database on shutdown), then export it:

```bash
ros2 run aerobloom_perception export_map lab
```

| File | What it is |
| --- | --- |
| `rtabmap.db` | RTAB-Map's database. The only file you can fly on (localization needs its images and features). |
| `map.yaml`, `map.pgm` | 2D occupancy grid, loads in Nav2's `map_server` |
| `map_octomap.bt` | 3D OctoMap |
| `map_obstacles.ply`, `map_free.ply` | Occupied and seen-free voxels (what the navigator plans with) |
| `map_cloud.ply` | Coloured point cloud, for viewing |

`map_octomap.ply` from `rtabmap-export` paints free voxels white among the occupied ones;
use `map_obstacles.ply` when you need only obstacles. For a readable 3D model, export a
textured mesh with `rtabmap-export --mesh --texture maps/<name>/rtabmap.db` and open it in
MeshLab, or browse the map with `rtabmap-databaseViewer maps/<name>/rtabmap.db`.

#### Maps from the RTAB-Map iPhone app (with AprilTags)

A LiDAR iPhone/iPad Pro makes far better maps than the drone, and is how we map now. Put
the AprilTags up first (36h11, 15 cm; IDs above 0, since RTAB-Map rejects tag 0), scan
slowly passing each tag within ~1.5 m, then share the map's `.db` from the Files app (On My
iPhone, RTAB-Map; "Export" in the app gives a mesh, not the database).

Rebuild it for our setup. Three things differ from the phone:
- The app writes RTAB-Map 0.24 databases and ours is 0.23, which refuses them. The table
  layout is identical, so relabel a copy.
- The app uses BRIEF features, which our OpenCV can't compute, so localizing would crash.
  `--Mem/UseOdomFeatures false` re-extracts ORB features from the stored images.
- Tags are detected and stored as landmarks, plus 3D obstacle grids with free space.

```bash
cp phone_scan.db /tmp/scan.db
python3 -c "import sqlite3; c = sqlite3.connect('/tmp/scan.db'); c.execute(\"update Admin set version='0.23.13'\"); c.commit()"
mkdir -p maps/lab
rtabmap-reprocess -pub_loops --Mem/UseOdomFeatures false --Kp/DetectorStrategy 8 \
  --Vis/FeatureType 8 --Kp/MaxFeatures 500 --Vis/MaxFeatures 1000 --GFTT/QualityLevel 0.001 \
  --Mem/GenerateIds true --RGBD/MarkerDetection true --Marker/Dictionary 20 \
  --Marker/Length 0.15 --RGBD/CreateOccupancyGrid true --Grid/3D true --Grid/RayTracing true \
  --Grid/RangeMax 5 /tmp/scan.db maps/lab/rtabmap.db
ros2 run aerobloom_perception export_map lab      # also writes tag_poses.yaml
```

`rtabmap-info maps/lab/rtabmap.db` should show `dim=32` words and a `Landmark:` count. The
tags appear in RViz as `tag_<id>` frames under `map`.

`navigation.launch.py` reads the map's feature and tag settings from the database and
overrides the phone settings that break live localization (frame ids, re-optimizing the
whole map on each fix). It shows and plans on the exported files (`map_publisher`, topics
under `/map_static`) since the map does not change while localizing, and draws the RViz
grid on the floor (`floor` frame), as phone maps start at hand height.

To check localization before flying, carry the drone (motors off) from where the scan
started, facing a tag; it is localized once `ros2 run tf2_ros tf2_echo map base_link`
prints a pose and `base_link` shows up in the right place in RViz.

If it won't localize, `ros2 topic echo /rtabmap/info --field loop_closure_id` (also
`proximity_detection_id`, `landmark_id`) shows each match with the map as a non-zero id.
RTAB-Map holds back the first match after it starts or after tracking was lost, so it
takes two. Tags count from up to 3 m (`Marker/MaxRange`); their pose comes from their
corners and the 0.15 m size, not from the predicted depth.
- Tags seen (`landmark_id`) but it still won't localize: RTAB-Map's author suggests
  `navigation.launch.py map:=lab rtabmap_args:='--RGBD/LocalizationPriorError 0.01'`.
  `rtabmap_args` adds any RTAB-Map parameter, last, so it wins.
- The Tello's camera is very different from the phone. For that, he suggests SIFT, which
  copes better with a different resolution and field of view: reprocess as above into a
  new folder with `--Kp/DetectorStrategy 1 --Vis/FeatureType 1` (no `GFTT/QualityLevel`),
  copy over `waypoints.yaml`, run `export_map`, and compare. Odometry then uses SIFT too,
  so check it keeps up.

#### Telling the drone where it is

![Map once with an iPhone LiDAR scan and AprilTags, localize live from the Tello's camera, plan 3D A* paths; beside it the lab map in RViz with the drone at home and its planned path](../../docs/images/drone-localization.jpg)

`navigation.launch.py` runs the `localizer`, which decides where the drone is on the map
(it owns `map -> odom`) from every source that can say so:

| Source | When |
|---|---|
| **2D Pose Estimate** (RViz toolbar) | Click where the drone is and drag the way it faces. Always taken. |
| **`start_at:=home`** | It starts localized on that waypoint, e.g. the dock (save `home` hovering over it). |
| **Tags** | Any tag on the map (`tag_poses.yaml`) seen within 3 m: checkpoint tags and plant tags. |
| **RTAB-Map** | Each time it matches the camera to the map (`/rtabmap/localization_pose`). |

Between fixes the drone moves with odometry. A fix that puts the drone further from where
odometry has it than 0.5 m (plus 15 cm per metre flown and 1 cm per second since the last
fix) or 20° is ignored until a different source agrees with it (or the same one, after
10 s with no fix taken), so one bad tag pose or a wrong match can't throw it across the
map; the log says when that happens. Height always comes from the Tello's height sensor.
Each accepted fix is published on `/localization/fix`, and the inspector only leaves for
the plant once one is recent. `localizer:=false` goes back to RTAB-Map alone.

Odometry, how the drone tracks its motion between fixes, is `odometry:=camera` (RTAB-Map's
visual odometry, the default) or `odometry:=tello` (the Tello's own speeds and compass).
Use `tello`: on the same route in the sim, camera odometry drifted 3-4 m on average, while
`tello` with the localizer stayed within 0.12 m on average (0.33 m worst), with the sim
Tello's speeds and compass given realistic errors. It also flew the first real inspection.

```bash
ros2 launch aerobloom_bringup navigation.launch.py map:=lab odometry:=tello start_at:=home
```

A tag that moved, or one the scan placed badly, can be saved again from the drone, once
it is localized some other way (home, 2D Pose Estimate, other tags): hover 1-2 m in front
of it, facing it, then

```bash
ros2 run aerobloom_navigation tag save 1     # writes maps/<map>/tag_poses.yaml (old: .bak)
ros2 run aerobloom_navigation tag list
```

and restart `navigation.launch.py`. In the sim it put a tag within 0.22 m (0.04 m in
height). `camera_pitch:=` (rad, down) is for a camera that isn't level; the sim's is 0.1.

What the first real inspections taught (lab map, tag 1, `odometry:=tello start_at:=home`):

- A `home` saved while the drone was mislocalized sent every flight off by the same 1.4 m.
  `start_at` is now only an assumption: the first RTAB-Map or tag fix within 2 m replaces
  it, with a warning to save `home` again.
- The Tello rounds its speeds down to whole dm/s, so odometry came up ~1 m short over 3.5 m
  and the drone flew past the plant. `tello_odometry` adds half a step back
  (`speed_offset_dms`, 0.5; `ros2 param set /tello_odometry speed_offset_dms 1.0` if it
  still overshoots).
- What fixed it for good: within 3.5 m of the tag it's flying to, the navigator faces the
  tag (`face_target_within`) and slides along the path, so the localizer corrects it from
  the tag all the way in. The inspector stands 1.2 m from the tag (`standoff_distance`),
  clear of the plants below it.
- Landed, the real Tello's ToF reads 6553 (no reading), not 10 like the sim's; the
  inspector took it for flying and never took off.
- RTAB-Map nudged the drone 20-30 cm at a time while it filmed, so the photo square chased
  moving corners for 48 s. Within `tag_priority_s` (2 s) of a tag fix, RTAB-Map's fixes now
  wait, and the square flies at 30 cm/s with 1 s per photo, 10 cm corners and 4 s at most per
  corner: about 30 s for the square instead of 48 on the first real flight.

#### Tello state and odometry

`camera_feed_publisher` publishes the raw state packet on `tello/state`
(`aerobloom_interfaces/msg/TelloState`, the Tello's own units). `tello_odometry` turns it
into `nav_msgs/Odometry` on `tello/odom`. Measured on our drone: speeds are dm/s in the frame
the yaw reading uses (not the body frame), y right and z down, yaw clockwise; speeds and ToF
only read while flying, in 0.1 m/s steps, so it is a short-term guess, not a position.

### Navigation

Navigate on a saved map without mapping:

```bash
ros2 launch aerobloom_bringup navigation.launch.py map:=lab
```

It runs the same camera, depth and RTAB-Map pipeline (that is how the drone knows where it
is), but RTAB-Map only localizes and the map is not changed. Take off with
`keyboard_teleop` facing something you mapped, wait for the drone to appear on the map in
RViz, then give it a goal:

- **Publish Point** (RViz toolbar): click an obstacle box on something, and the drone
  hovers `inspect_distance` (0.8 m) back and `inspect_height` (0.3 m) above it, facing it,
  backing off or climbing if that spot is blocked. Click the floor to just fly there.
- **2D Goal Pose**: fly there at the current height.
- A goal with a height above the floor:

  ```bash
  ros2 topic pub --once /goal_pose geometry_msgs/msg/PoseStamped \
    "{header: {frame_id: map}, pose: {position: {x: 2.0, y: 1.0, z: 1.2}, orientation: {w: 1.0}}}"
  ```

The orange line in RViz is the planned path, the orange arrow where it will stop.
The drone itself is drawn 3x life size, with a red arrow the way it faces (`drone_marker`,
on `drone/marker`); `ros2 param set /drone_marker scale 5.0` makes it bigger.
`vslam.launch.py` runs the navigator too, so goals also work while mapping.

Waypoints are stored per map in `maps/<name>/waypoints.yaml`. Fly to a spot by hand, then:

```bash
ros2 run aerobloom_navigation waypoint save bed_1
ros2 run aerobloom_navigation waypoint go bed_1
ros2 run aerobloom_navigation waypoint list
ros2 run aerobloom_navigation waypoint route bed_1 bed_2 home
ros2 run aerobloom_navigation waypoint mission     # fly the route, photo at each stop
ros2 run aerobloom_navigation waypoint delete bed_1
```

Mission photos go to `maps/<name>/inspections/<time>/`. The `inspection/request` service
(`aerobloom_interfaces/srv/RequestInspection`) also flies the saved route.

Other nodes send goals with the `nav/go_to` action (`aerobloom_interfaces/action/GoTo`),
which reports when the drone gets there or why it couldn't (no path, lost localization,
cancelled, or replaced by another goal). Coordinates are in `map`. With `standoff: true`
the target is something to look at; if it has an orientation, the drone stays within
`tag_spread` (60°) of its z axis, so it hovers in front of a tag's face:

```bash
ros2 action send_goal --feedback /nav/go_to aerobloom_interfaces/action/GoTo \
  "{target: {header: {frame_id: map}, pose: {position: {x: 5.84, y: 0.95, z: 0.34},
    orientation: {x: -0.139, y: 0.669, z: 0.713, w: -0.161}}}, standoff: true}"
```

Try goals without the drone on a map's exports, with a pretend drone that flies them:

```bash
ros2 launch aerobloom_bringup dry_run.launch.py map:=lab
```

Waypoints and photos from a dry run go to `/tmp/aerobloom_dry_run`, never into the map's
folder.

How it works (`aerobloom_navigation/planner.py`): RTAB-Map's occupied voxels become a
distance field (distance to the nearest obstacle), and A* searches it in 3D keeping
`safety_radius` (0.3 m) of clearance, preferring the middle of free space, space the
camera has actually seen (ray traced while mapping), and `cruise_altitude` (1.0 m above
the floor), so it uses the aisles and only goes over or under things when that is clearly
shorter. It searches near the start and goal first (weighted A*, 15 cm voxels), so plans
take about a second even on a whole lab. The path is shortcut where line of sight allows. The tracker follows it with velocity commands, turning while it moves so the
camera faces roughly where it is going, slowing for corners and braking for the goal, and
compensates for VSLAM's pose latency. It replans if a map update blocks the path or the
drone drifts off it. The Tello only takes velocity sticks, so there is no minimum-snap
trajectory optimization; its own controller handles attitude and thrust.

Height comes from the Tello's own sensor (`h`, measured from takeoff with its downward ToF
and barometer), not VSLAM, whose heights from monocular depth drift by a metre or more;
x, y and heading still come from VSLAM (`aerobloom_navigation/drone_pose.py`). That
assumes it took off from the floor; from a dock on a table, launch with
`takeoff_height:=<dock height in m>`, which sets it on both the navigator and the
inspector. RViz still draws VSLAM's height. The floor is estimated from the map: check the
navigator's `Floor at z=` log line against the floor in RViz, since every height is
measured from it.

Safety:
- Teleop shows `AUTO` while the navigator flies. Any movement key cancels the goal and
  gives you control back, as do `L`, `Backspace` and `Esc`.
- If VSLAM stops tracking the drone hovers, and gives up the goal after 8 s.
- When tracking comes back, odometry carries on from its last good pose
  (`Odom/ResetCountdown 1`), so the drone's place on the map is off by however far it
  moved while lost, until RTAB-Map next matches the camera to the map. Fly slowly and keep
  mapped things or checkpoint tags in view.
- Unseen space costs 4x (`unseen_cost`; 0 forbids it). Maps made before ray tracing have
  no free-space layer, so there everything not occupied counts as seen.

Tune live, e.g. `ros2 param set /navigator max_speed 0.4` (`safety_radius`,
`inspect_distance`, `min_altitude`/`max_altitude` above the floor, `resolution`, ...);
defaults are at the top of `navigator.py`.

### Plant inspection

`navigation.launch.py` also runs `tag_detector` (AprilTag 36h11, 0.15 m, poses on
`tags/detections`), `video_recorder`, `video_uploader` and the `inspector`, which
inspects one plant: flies to its tag, checks it is the right ID, lines up on it, films a
40 cm square in front of it with a photo head-on and at each corner, flies back to the
dock and lands. Each photo goes to the dashboard as it's taken, as an inspection of the
plant's bed. The tag finds the plant; `aim_cm: [right, up]` on the plant in
`tag_roles.yaml` (cm from the tag's centre to the plant's) moves the photos and the square
onto the plant itself.

![The 7 steps of an inspection, the photos going to SAM 3 in the app, and the safety checks](../../docs/images/inspection-steps.png)

A real inspection in the lab, the phone's video next to the laptop's screen (RViz, the
Tello's camera, the inspector's feedback), synced:

![The drone lining up on the apple's tag, next to the laptop screen during the same moment](../../docs/images/real-inspection.jpg)

```bash
ros2 run aerobloom_navigation waypoint save home    # hovering over the dock; else it returns
                                                    # to where the inspection started
ros2 action send_goal --feedback /inspect_plant \
  aerobloom_interfaces/action/InspectPlant "{plant_id: plant_1}"
```

Flying to a bed from the dashboard does the same: `dashboard_bridge` runs `inspect_plant`
on each plant `tag_roles.yaml` puts in that bed, one after another.

What each tag marks (dock 0, checkpoints 1-10, plants 20-29 and their dashboard beds, plus
the lab's `apple`, 5 cm under checkpoint tag 1, for bed 1) is in
`aerobloom_bringup/config/tag_roles.yaml`; the plant's tag must be in the map's
`tag_poses.yaml`. Settings (standoff distance, the square's size, speed, corner dwell and
move order, every state's timeout, ...) are in `aerobloom_bringup/config/inspection.yaml`
and can be changed live with `ros2 param set /inspector ...`.

Before taking off, the inspector checks what would otherwise only fail in the air: the
Tello's state is coming in, the navigator and video_recorder are up, there's a map, the
plant's tag is on it, and the square can keep `pattern.min_tof_cm` (50 cm) over the floor.
The square comes down 20 cm below the aim, so aim at least 70 cm up; for a tag 30 cm up,
`aim_cm: [0, 40]`. A little short, it flies the square up to `pattern.max_lift_cm` (20 cm)
higher; far too low, it refuses and says which `aim_cm` would work. These checks fail as
`TAKEOFF: ...` with the drone still on the ground.

Once up, it waits to have been localized in the last 30 s (`localization_max_age`): a
fix from the localizer on `/localization/fix` (see "Telling the drone where it is"), or
with `localizer:=false`, RTAB-Map matching the camera to the map (a loop closure, a nearby
node or a tag on `/rtabmap/info`, each only if RTAB-Map accepted it), since odometry
alone drifts from the map. If that doesn't happen within `timeout.takeoff`
(40 s), it lands back where it took off, or, if teleop took it off, hovers for you. On the
dry run and the sim there's no RTAB-Map, so it doesn't wait;
`ros2 param set /inspector localization_fix_topic ""` (or `localization_topic` with
`localizer:=false`) turns the wait off on the real drone.

States: TAKEOFF (if landed) -> NAVIGATE (`nav/go_to` to a standoff facing the tag) ->
VERIFY_TAG (5 sightings in a row of the right ID; looks 30° each way if it can't see it;
never films another tag) -> ALIGN (centres the tag at the standoff distance, square to
it; out of time with the tag in view, it films from where it is) -> RECORD_START (checks
the square keeps `pattern.clearance` from the map and enough height over the ground by
the ToF, raising it if needed, starts the recorder) -> PATTERN (closed loop on the
drone's pose, dwelling and taking a photo at the aim and each corner) -> RECORD_STOP ->
RETURN_TO_DOCK -> LAND -> DELIVER.

- Teleop shows `AUTO` while it runs; any movement key or cancelling the action stops it
  and hovers for you. `Backspace` is still the emergency stop.
- Anything else that goes wrong (a timeout, no path, wrong or missing tag, lost
  localization) flies home and lands (`on_failure: home`; `hover` leaves it to you), as
  does a battery under `min_battery` (20%). The result says which state failed and why.
- The navigator ignores other goals while an inspection runs.

Photos and video: `video_recorder` (`aerobloom_drone`) films only the square. Each
inspection gets its own folder, `media/inspections/<plant>/<time>/`, with `video.mp4`
(H.264, real timing even when the WiFi stream stutters, playable in a browser), the
inspector's snapshots as `photo_1.jpg` to `photo_5.jpg` (head-on, then the 4 corners), and
`inspection.json`: plant, tag, map, the square's settings, duration, frame counts and the
photos. `bag:=true` on it also records a rosbag of the camera, TF, Tello state, tag
detections and `cmd_vel`. `video_uploader` (`aerobloom_bridge`) posts each photo, as soon
as it's taken (`live:=false` on it waits until the drone has landed, so SAM 3 doesn't
share the GPU with the depth network mid-flight), to the dashboard backend
(`POST /api/beds/<bed_id>/inspections`, `backend:=` on the launch, default
`http://localhost:8000`, signed in with `AEROBLOOM_DEVICE_TOKEN` as in Dashboard above),
to the bed set for that plant in `tag_roles.yaml`; SAM 3 outlines the plants and the
photos show up under that bed. It retries until the backend answers, notes each photo it
sent in `upload.json` next to them (so nothing goes up twice), and keeps the local files.
If the video fails, the photos still go up. Photos with no plants found are skipped; the
video stays on the laptop (the backend takes photos only). Plants with `bed_id: null` stay
on the laptop; set `bed_id` to the bed's id in the dashboard, and the uploader picks it up
without a restart. The dry run flies without filming (`recorder_required` is false
there); elsewhere, `ros2 param set /inspector recorder_required false` does the same.

Testing in steps:

```bash
ros2 launch aerobloom_bringup dry_run.launch.py map:=labmapgood     # no drone; fake tags
ros2 launch aerobloom_bringup navigation.launch.py map:=labmapgood dry_run:=true
ros2 param set /inspector skip_to PATTERN    # just the square, right where it is
```

- `dry_run.launch.py`: the pretend drone reports the tags in the map's `tag_poses.yaml`
  whenever its camera would see them, so whole inspections run without the Tello.
- `dry_run:=true`: the real Tello streams video and state, but takeoff, land and sticks
  are only logged (`[dry run] rc ...`). Carry it by hand to see what the inspector would
  do; set `height_source vslam` on `/navigator` and `/inspector` too, since a held drone
  reports no height.
- `skip_to`: `VERIFY_TAG` or `ALIGN` start in front of the tag, `PATTERN` flies only the
  square where the drone is (still checked against the map). Set it back with `""`.

#### Checklist for a real inspection

Once per laptop, and again when something changes:

1. Build as in [Build](#build), again after pulls.
2. The dashboard (`app/backend/README.md`): `supabase start` in `app/`, `.env` in
   `app/backend`, `uv run fastapi dev main.py`, and `pnpm dev` in `app/frontend`. Export
   the drone's token where you launch ROS: `export AEROBLOOM_DEVICE_TOKEN=abd_...` (the
   local seed's is `abd_local_drone`, for its Demo garden).
   On Fedora, outside the distrobox: the Supabase CLI, 2.112 or newer (older ones fail
   under SELinux on Fedora), from the `.rpm` on its GitHub releases or `npx supabase`, on
   the Podman that distrobox already uses:

   ```bash
   systemctl --user enable --now podman.socket          # once
   export DOCKER_HOST=unix:///run/user/$UID/podman/podman.sock
   export SUPABASE_TELEMETRY_DISABLED=1 SUPABASE_NO_UPDATE_NOTIFIER=1
   supabase start -x edge-runtime,logflare,vector       # in app/
   ```

   The app has no edge functions, and the other two only feed Studio's Logs page; leaving
   them out saves memory (every service wants about 7 GB of RAM) and the Podman socket
   mount that SELinux can trip on. The first start downloads the images, on real
   internet; after that it starts offline. Podman's networking takes the laptop's
   addresses when it starts; that only breaks containers calling the laptop, which
   this app doesn't do, so the dashboard should keep working when the WiFi changes to the
   Tello's. Check it does; if not, `supabase stop && supabase start` (the data is kept).
3. SAM 3, while online: accept the licence at https://huggingface.co/facebook/sam3 (it can
   take a while to be approved), `uv run hf auth login` in `app/backend`, then inspect one
   photo with the `curl` in `app/backend/README.md` so the ~3.5 GB download is done before
   flying. The Tello's WiFi has no internet, so then `export HF_HUB_OFFLINE=1` in the
   backend's shell and in the ROS shell: both load models with transformers, which
   otherwise checks every file online first and, with no internet, takes minutes. (The
   depth model downloaded the first time VSLAM ran.) SAM 3 runs in full precision and
   needs roughly 6-9 GB of GPU memory next to the depth model; check `nvidia-smi`. Short
   of that the photos fail to process, and the uploader keeps retrying them.
4. The map: the plant's tag in `maps/<map>/tag_poses.yaml` (scan it in, then `export_map`),
   and `waypoint save home` hovering over the dock.
5. `tag_roles.yaml`: the plant's `bed_id` is a bed in the drone's garden, and `aim_cm` puts
   the aim 70+ cm above the floor (see above). With `--symlink-install` edits apply on the
   next launch.
6. With a second network adapter for internet, stop the Tello's WiFi taking the default
   route: `nmcli con mod <tello connection> ipv4.never-default yes ipv6.never-default yes`,
   reconnect, and check `ip route` shows the default route on the other adapter.

Each flight:

1. On the Schedule page, turn off inspection flights you don't want: scheduled flights fly
   the real drone, and the local seed has an active daily one at 07:30.
2. Start the dashboard, then `navigation.launch.py map:=<map> odometry:=tello`
   (`start_at:=home` when it starts on the dock, `takeoff_height:=` for a raised dock) and
   `keyboard_teleop` in another shell. Power the Tello on last: left idle, it overheats
   and shuts off within a couple of minutes.
3. Take off with teleop facing something you mapped, wait until the drone shows up in the
   right place in RViz, then fly to the bed from the dashboard (or `send_goal`). Keep a
   hand on teleop: any movement key takes over, and some failures leave it hovering.
   Flying straight from the dock works too if it faces something mapped or a tag: it
   waits up to 40 s for a fix (see "Telling the drone where it is"), else lands again.
4. Plan on 6-8 minutes of flying per battery: `min_battery` sends it home at 20% and the
   Tello lands itself at about 10%.
5. Light it brightly and evenly, like during the scan, and fly over a textured floor:
   the Tello's own position hold drifts over plain or shiny floors.

Tests (the mission tests fly whole inspections on the pretend drone, about a minute each):

```bash
python3 -m pytest src/aerobloom_navigation/test src/aerobloom_drone/test/test_video.py \
  src/aerobloom_bridge/test/test_video_uploader.py
```

### Simulator

The whole stack can fly the simulator in `sim/` instead of the Tello: the real
`tag_detector`, navigator, inspector, recorder, uploader and dashboard bridge, on the
sim's rendered camera, with RViz (`aerobloom_sim/rviz/sim.rviz`: navigation's view with the
drone's camera) and a sim window: a chase cam of the drone plus its camera, teleop with
`keyboard_teleop`'s keys, and the garden's time and weather keys. Its garden has five raised beds with an AprilTag sign at the front
of each (tags 20-24, `plant_1` to `plant_5` in `aerobloom_sim/config/tag_roles.yaml`).
No VSLAM: the sim publishes the drone's true pose as `map -> base_link`, and the garden is
exported as the map `maps/sim_garden` on every launch (`waypoints.yaml` with `home` over
the pad is written once, so waypoints you save there stay).

One-time setup, inside the box, so ROS's Python can render on the GPU (without it the sim
falls back to a basic renderer):

```bash
pip install --user --break-system-packages moderngl
```

```bash
ros2 launch aerobloom_sim sim.launch.py                  # rviz:=false dashboard:=false
ros2 action send_goal --feedback /inspect_plant \
  aerobloom_interfaces/action/InspectPlant "{plant_id: plant_1}"
```

It takes off from the pad, inspects and lands again in about a minute and a half; the
photos and video go to `media/sim_inspections/`, kept apart from the real drone's.

With the dashboard's Simulation garden (`uv run seed_sim_garden.py <email>` in
`app/backend`, see its README), its five beds are the sim's: the launch fills their ids into
`aerobloom_sim/config/tag_roles.yaml` for `plant_1`-`plant_5` (tags 20-24), and gives the
drone nodes the sim drone's token, both from `sim/garden.json`. The dashboard shows the sim camera live, "Fly to
Bed N and inspect" sends the drone, the schedule's inspection flights fly the beds on
their own, and the photos land on the bed with SAM 3's plant outlines. The launch also
runs the simulated garden, the `garden` node: its clock, season and weather, and the
beds' Caretakers (sensors and pumps). Its settings are the sim window's Garden panel and
keys, or `ros2 param set /garden ...`, and the cameras draw its time of day, season and
weather. The whole setup, every way to send the drone and what's not done yet are in
`sim/README.md`.

The real VSLAM on the sim, instead of the true pose:

```bash
ros2 launch aerobloom_sim sim_vslam.launch.py map:=sim_truth odometry:=truth   # map it, like an iPhone scan
ros2 run aerobloom_perception export_map sim_truth                             # after stopping it
cp maps/sim_garden/waypoints.yaml maps/sim_truth/                              # home on the pad
ros2 launch aerobloom_sim sim_vslam.launch.py localize:=true map:=sim_truth odometry:=tello start_at:=home
```

Mapping runs `vslam.launch.py` (Outdoor depth model, the sim camera's calibration) and
records the tags as landmarks. `odometry:=truth` builds the map on the true pose, so it is
accurate like the iPhone's LiDAR scans; `camera` and `tello` map on that odometry instead.
`localize:=true` runs `navigation.launch.py` as for the Tello (the localizer, the
inspector and the rest), so whole inspections fly on it. The sim Tello's speeds and
compass err like a real one's (`odom_error:=`, 0 for exact). `vslam_check` compares the
pose with the true one, logging the error every 5 s and publishing it on
`sim/vslam_error/{position,height,yaw}` (`rqt_plot`); with the map's `tag_poses.yaml` it
lines the two up on the tags. Publish Point, 2D Goal Pose, waypoints and `keyboard_teleop`
work as usual. The sim camera matches the real one's focal
length (`aerobloom_sim/config/sim_camera.yaml`), and `sim/pose` always has the true pose.

### Camera calibration

`aerobloom_bringup/config/tello_camera.yaml` is our Tello calibrated at 960x720 (0.27 px
median error). Redo it for a different drone with a checkerboard, printed or on a monitor
(`--size` counts inner corners, `--square` is in metres):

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
