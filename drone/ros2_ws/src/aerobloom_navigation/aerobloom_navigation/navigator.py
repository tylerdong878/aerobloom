import math
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import rclpy
import yaml
from aerobloom_interfaces.action import GoTo
from aerobloom_interfaces.srv import RequestInspection, WaypointCommand
from geometry_msgs.msg import PointStamped, PoseStamped, Twist
from nav_msgs.msg import Path as PathMsg
from rcl_interfaces.msg import SetParametersResult
from rclpy.action import ActionServer, CancelResponse
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy, qos_profile_sensor_data
from rclpy.task import Future
from sensor_msgs.msg import CompressedImage, PointCloud2
from sensor_msgs_py import point_cloud2
from std_msgs.msg import Bool, Empty
from visualization_msgs.msg import Marker, MarkerArray

from .drone_pose import DronePose
from .planner import path_clear, plan, standoff

# Resolves into src/ because the workspace is built with --symlink-install
MAPS_DIR = Path(__file__).resolve().parents[3] / "maps"

DEFAULTS = {
    "map_topic": "/rtabmap/octomap_occupied_space",
    "free_topic": "/rtabmap/octomap_empty_space",
    "image_topic": "/camera/image_raw/compressed",
    "map_frame": "map",
    "base_frame": "base_link",
    "map_name": "scratch",       # waypoints and inspection photos live in maps_dir/map_name
    "maps_dir": str(MAPS_DIR),
    "resolution": 0.15,          # planning voxel size (m)
    "safety_radius": 0.3,        # minimum clearance (Tello ~0.1 m radius + margin)
    "comfort_radius": 0.6,       # clearance below this costs extra, centring the path
    "unseen_cost": 4.0,          # cost multiplier for space the camera never saw; 0 forbids it
    "min_altitude": 0.4,         # above the floor, which is estimated from the map, since
    "max_altitude": 2.0,         # phone-made maps start at hand height, not on the ground
    "cruise_altitude": 1.0,      # preferred height above the floor; climbing over or under
    "altitude_weight": 1.5,      # things costs this much extra per metre away from it
    "max_speed": 0.3,            # m/s
    "min_speed": 0.08,           # the Tello ignores tiny stick values
    "max_accel": 0.4,            # m/s^2, also sets how early it brakes
    "max_vertical_speed": 0.2,
    "max_yaw_rate": 0.6,         # rad/s
    "speed_per_stick": 1.0,      # m/s at full stick, roughly; the loop corrects the rest
    "yaw_rate_per_stick": 1.5,   # rad/s at full stick
    "lookahead": 0.35,           # shorter cuts corners less, longer is smoother
    "goal_tolerance": 0.2,
    "yaw_tolerance": 0.17,
    "turn_before_move": 1.0,     # rad of heading error above which it turns in place
    "face_target_within": 3.5,   # m: closer than this to what it's going to look at (a
                                 # tag), it faces that instead of the way it flies, so the
                                 # localizer keeps seeing the tag (0: never)
    "replan_deviation": 0.8,
    "pose_timeout": 1.0,
    "lost_abort": 8.0,
    "height_source": "tello",    # tello: height from the Tello's sensor (see drone_pose.py);
    "takeoff_height": 0.0,       # vslam: from VSLAM. takeoff_height: dock above the floor
    "inspect_distance": 0.8,     # Publish Point: hover this far from the clicked point
    "inspect_height": 0.3,       # ...and this much above it, looking slightly down at it
    "tag_spread": 60.0,          # deg: how far round from a tag's face a standoff may be
    "hover_time": 3.0,           # missions: settle this long at each waypoint before the photo
}

DT = 0.1


class Navigator(Node):
    """Flies the Tello to 3D goals on the VSLAM map.

    Plans on RTAB-Map's OctoMap (see planner.py) and tracks the path by publishing
    cmd_vel, the same topic keyboard_teleop uses, so camera_feed_publisher flies it.
    The Tello only takes velocity sticks, so this is a carrot follower with a speed
    profile rather than a trajectory optimizer: its own controller handles attitude.

    It keeps the camera pointed roughly where it is going, since VSLAM can only
    localize on what the camera sees.

    Goals:
        goal_pose        PoseStamped in map; z is height above the floor, <= 0 keeps altitude
        clicked_point    RViz Publish Point: hover in front of that point, facing it
        nav/waypoint     WaypointCommand service: save / go / list / route / mission
        inspection/request   RequestInspection: fly the saved route, photo at each stop
        nav/go_to        GoTo action: fly to a pose, or hover facing a tag; succeeds once
                         there, fails on no path, lost localization, cancel or a new goal
        nav/cancel       Empty
    Out:
        cmd_vel, nav/path, nav/markers, nav/active (Bool at 2 Hz; teleop yields while true)
    """

    def __init__(self):
        super().__init__("navigator")
        for name, default in DEFAULTS.items():
            self.declare_parameter(name, default)
        self.cfg_ = {name: self.get_parameter(name).value for name in DEFAULTS}
        self.add_on_set_parameters_callback(self.on_set_parameters)

        self.pose_ = DronePose(self, self.cfg_)

        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL,
                             reliability=ReliabilityPolicy.RELIABLE)
        self.create_subscription(PointCloud2, self.cfg_["map_topic"], self.map_callback, latched)
        self.create_subscription(PointCloud2, self.cfg_["free_topic"], self.free_callback, latched)
        self.create_subscription(CompressedImage, self.cfg_["image_topic"], self.image_callback,
                                 qos_profile_sensor_data)
        self.create_subscription(PoseStamped, "goal_pose", self.goal_callback, 10)
        self.create_subscription(PointStamped, "clicked_point", self.clicked_callback, 10)
        self.create_subscription(Empty, "nav/cancel", lambda _: self.stop("cancelled"), 10)
        # The inspector republishes this at 2 Hz while it runs; only nav/go_to (its own
        # goals) is accepted meanwhile
        self.inspecting_until_ = 0.0
        self.create_subscription(Bool, "inspection/active", self.inspection_active_callback, 10)
        self.create_service(WaypointCommand, "nav/waypoint", self.waypoint_callback)
        self.create_service(RequestInspection, "inspection/request", self.inspection_callback)
        self.go_to_server_ = ActionServer(self, GoTo, "nav/go_to", self.go_to_execute,
                                          cancel_callback=lambda _: CancelResponse.ACCEPT)
        self.cmd_pub_ = self.create_publisher(Twist, "cmd_vel", 10)
        self.path_pub_ = self.create_publisher(PathMsg, "nav/path", latched)
        self.marker_pub_ = self.create_publisher(MarkerArray, "nav/markers", latched)
        self.active_pub_ = self.create_publisher(Bool, "nav/active", 10)

        self.obstacles_ = np.empty((0, 3))
        self.floor_ = 0.0
        self.free_ = None
        self.jpeg_ = None
        self.goal_ = None            # (position, yaw, label)
        self.path_ = None
        self.progress_ = 0
        self.lost_since_ = None
        self.last_v_, self.last_yaw_rate_ = np.zeros(3), 0.0
        self.mission_ = []           # remaining (name, position, yaw)
        self.mission_dir_ = None
        self.hold_until_ = None
        self.target_ = None          # clicked point being inspected, for RViz
        self.go_to_ = None           # (goal handle, Future) of the running nav/go_to

        self.waypoints_, self.route_ = {}, []
        self.load_waypoints()

        self.create_timer(DT, self.control_step)
        self.create_timer(0.5, lambda: self.active_pub_.publish(Bool(data=self.goal_ is not None)))
        self.get_logger().info(
            f"Map '{self.cfg_['map_name']}', {len(self.waypoints_)} waypoints. Waiting for a goal "
            "(RViz 2D Goal Pose or Publish Point, goal_pose, or nav/waypoint)")

    def band(self):
        """Allowed altitudes in map coordinates."""
        return self.floor_ + self.cfg_["min_altitude"], self.floor_ + self.cfg_["max_altitude"]

    def on_set_parameters(self, params):
        for p in params:
            if p.name in self.cfg_:
                self.cfg_[p.name] = p.value
        return SetParametersResult(successful=True)

    # Inputs

    def map_callback(self, msg):
        self.obstacles_ = point_cloud2.read_points_numpy(msg, field_names=("x", "y", "z"))
        if len(self.obstacles_) > 100:
            floor = float(np.percentile(self.obstacles_[:, 2], 2))
            if abs(floor - self.floor_) > 0.1:
                self.get_logger().info(f"Floor at z={floor:.2f}")
            self.floor_ = self.pose_.floor = floor
        if self.path_ is not None and not path_clear(
                self.obstacles_, self.path_[self.progress_:], self.cfg_["resolution"],
                self.cfg_["safety_radius"], *self.band()):
            self.get_logger().info("Map update blocks the path, replanning")
            self.replan()

    def free_callback(self, msg):
        self.free_ = point_cloud2.read_points_numpy(msg, field_names=("x", "y", "z"))

    def image_callback(self, msg):
        self.jpeg_ = bytes(msg.data)

    def inspection_active_callback(self, msg):
        self.inspecting_until_ = time.monotonic() + 1.5 if msg.data else 0.0

    def inspecting(self):
        if time.monotonic() < self.inspecting_until_:
            self.get_logger().warn("An inspection is running, ignoring the goal")
            return True
        return False

    def goal_callback(self, msg):
        if self.inspecting() or not self.in_map_frame(msg.header.frame_id):
            return
        pose = self.pose()
        if pose is None:
            self.get_logger().error("No pose yet (is VSLAM tracking?), ignoring goal")
            return
        g = msg.pose.position
        z = self.floor_ + g.z if g.z > 0.0 else pose[0][2]
        self.mission_ = []
        self.set_goal(np.array([g.x, g.y, z]), yaw_of(msg.pose.orientation), "goal")

    def clicked_callback(self, msg):
        if self.inspecting() or not self.in_map_frame(msg.header.frame_id):
            return
        pose = self.pose()
        if pose is None:
            self.get_logger().error("No pose yet (is VSLAM tracking?), ignoring point")
            return
        target = np.array([msg.point.x, msg.point.y, msg.point.z])
        if target[2] - self.floor_ < 0.15:
            # A click on the floor means "go there", at the current height
            self.mission_, self.target_ = [], target
            to = target[:2] - pose[0][:2]
            yaw = math.atan2(to[1], to[0]) if np.linalg.norm(to) > 0.1 else pose[1]
            self.set_goal(np.array([target[0], target[1], pose[0][2]]), yaw, "point")
            return
        self.mission_ = []
        self.look_at(target, pose[0], self.cfg_["inspect_distance"], self.cfg_["inspect_height"])

    def look_at(self, target, approach_from, distance, height, spread=180, label="inspect"):
        """Hover in front of target, facing it; returns whether a path was found."""
        c = self.cfg_
        spot = standoff(self.obstacles_, target, approach_from, distance, height,
                        c["safety_radius"], *self.band(), c["resolution"], spread)
        if spot is None:
            self.get_logger().error(
                f"No safe spot with a view of ({target[0]:.2f}, {target[1]:.2f}, {target[2]:.2f})")
            return False
        ok = self.set_goal(spot[0], spot[1], label)
        if ok:
            self.target_ = target
            self.publish_markers()
        return ok

    async def go_to_execute(self, handle):
        req, c = handle.request, self.cfg_
        result = GoTo.Result()
        p, q = req.target.pose.position, req.target.pose.orientation
        target = np.array([p.x, p.y, p.z])
        pose = await self.fresh_pose()
        if not self.in_map_frame(req.target.header.frame_id):
            result.message = f"target must be in {c['map_frame']}"
        elif pose is None:
            result.message = "no pose (is VSLAM tracking?)"
        else:
            self.mission_ = []
            if not req.standoff:
                ok = self.set_goal(target, yaw_of(q), "go_to")
            elif q.x * q.x + q.y * q.y + q.z * q.z + q.w * q.w > 0.5:
                # Look from the side the target's z axis points to (a tag's face)
                face = target + np.array([2.0 * (q.x * q.z + q.w * q.y),
                                          2.0 * (q.y * q.z - q.w * q.x), 0.0])
                ok = self.look_at(target, face, req.standoff_distance or c["inspect_distance"],
                                  req.standoff_height or c["inspect_height"], c["tag_spread"],
                                  "go_to")
            else:
                ok = self.look_at(target, pose[0], req.standoff_distance or c["inspect_distance"],
                                  req.standoff_height or c["inspect_height"], label="go_to")
            if ok:
                done = Future()
                self.go_to_ = (handle, done)
                result.success, result.message = await done
            else:
                result.message = ("no safe spot with a view of it, or no path there"
                                  if req.standoff else "no path")
        if result.success:
            handle.succeed()
        elif handle.is_cancel_requested:
            handle.canceled()
        else:
            handle.abort()
        return result

    async def fresh_pose(self, timeout=2.0):
        """pose(), waiting a moment if it is stale: TF queues behind a plan in progress."""
        end = time.monotonic() + timeout
        while (pose := self.pose()) is None and time.monotonic() < end:
            done = Future()
            timer = self.create_timer(0.1, lambda: done.done() or done.set_result(None))
            await done
            self.destroy_timer(timer)
        return pose

    def finish_go_to(self, success, message):
        if self.go_to_ is not None:
            self.go_to_[1].set_result((success, message))
            self.go_to_ = None

    def in_map_frame(self, frame):
        if frame and frame != self.cfg_["map_frame"]:
            self.get_logger().error(f"Goals must be in {self.cfg_['map_frame']}, got {frame}")
            return False
        return True

    # Waypoints and missions

    def waypoint_file(self):
        return Path(self.cfg_["maps_dir"]) / self.cfg_["map_name"] / "waypoints.yaml"

    def load_waypoints(self):
        path = self.waypoint_file()
        if path.exists():
            data = yaml.safe_load(path.read_text()) or {}
            self.waypoints_ = {k: (np.array([v["x"], v["y"], v["z"]]), float(v["yaw"]))
                               for k, v in (data.get("waypoints") or {}).items()}
            self.route_ = list(data.get("route") or [])
        self.publish_markers()

    def save_waypoints(self):
        path = self.waypoint_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        data = {"waypoints": {k: {"x": round(float(p[0]), 3), "y": round(float(p[1]), 3),
                                  "z": round(float(p[2]), 3), "yaw": round(yaw, 3)}
                              for k, (p, yaw) in self.waypoints_.items()},
                "route": self.route_}
        path.write_text(yaml.safe_dump(data, sort_keys=False))
        self.publish_markers()

    def waypoint_callback(self, req, res):
        words = req.command.split()
        cmd, names = (words[0], words[1:]) if words else ("", [])
        res.success, res.message = self.waypoint_command(cmd, names)
        if res.success:
            self.get_logger().info(res.message)
        else:
            self.get_logger().warn(res.message)
        return res

    def waypoint_command(self, cmd, names):
        missing = [n for n in names if n not in self.waypoints_]
        if cmd == "save" and len(names) == 1:
            pose = self.pose()
            if pose is None:
                return False, "No pose (is VSLAM tracking?)"
            self.waypoints_[names[0]] = (pose[0], pose[1])
            self.save_waypoints()
            p = pose[0]
            return True, f"Saved {names[0]} at ({p[0]:.2f}, {p[1]:.2f}, {p[2]:.2f})"
        if cmd == "delete" and len(names) == 1:
            if missing:
                return False, f"No waypoint {names[0]}"
            del self.waypoints_[names[0]]
            self.route_ = [n for n in self.route_ if n != names[0]]
            self.save_waypoints()
            return True, f"Deleted {names[0]}"
        if cmd == "list":
            lines = [f"{k}: ({p[0]:.2f}, {p[1]:.2f}, {p[2]:.2f}) yaw {math.degrees(y):.0f}"
                     for k, (p, y) in self.waypoints_.items()]
            return True, "\n".join(lines + [f"route: {' '.join(self.route_) or '(none)'}"])
        if cmd == "route":
            if missing:
                return False, f"Unknown waypoints: {' '.join(missing)}"
            self.route_ = names
            self.save_waypoints()
            return True, f"Route: {' '.join(names) or '(cleared)'}"
        if cmd == "go" and len(names) == 1:
            if missing:
                return False, f"No waypoint {names[0]}"
            return self.start_mission(names, photos=False)
        if cmd == "mission":
            if missing:
                return False, f"Unknown waypoints: {' '.join(missing)}"
            return self.start_mission(names or self.route_, photos=True)
        return False, ("Commands: save NAME, go NAME, delete NAME, list, route NAME..., "
                       "mission [NAME...]")

    def inspection_callback(self, req, res):
        res.accepted, res.message = self.start_mission(self.route_, photos=True)
        self.get_logger().info(f"Inspection requested by {req.requested_by or '?'}: {res.message}")
        return res

    def start_mission(self, names, photos):
        if self.inspecting():
            return False, "An inspection is running"
        if not names:
            return False, "No waypoints given and no route saved"
        if self.pose() is None:
            return False, "No pose (is VSLAM tracking?)"
        self.mission_dir_ = None
        if photos:
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            self.mission_dir_ = (Path(self.cfg_["maps_dir"]) / self.cfg_["map_name"]
                                 / "inspections" / stamp)
        self.mission_ = [(n, *self.waypoints_[n]) for n in names]
        self.next_waypoint()
        if self.goal_ is None:
            return False, "Could not plan to the first waypoint"
        where = f", photos in {self.mission_dir_}" if photos else ""
        return True, f"Flying {' -> '.join(names)}{where}"

    def next_waypoint(self):
        while self.mission_:
            name, pos, yaw = self.mission_[0]
            if self.set_goal(pos, yaw, name):
                return
            self.get_logger().warn(f"Skipping {name}: no path")
            self.mission_.pop(0)
        self.stop("mission complete")

    def take_photo(self, name):
        if self.mission_dir_ is None:
            return
        if self.jpeg_ is None:
            self.get_logger().warn(f"No camera image for {name}")
            return
        self.mission_dir_.mkdir(parents=True, exist_ok=True)
        path = self.mission_dir_ / f"{name}.jpg"
        path.write_bytes(self.jpeg_)
        self.get_logger().info(f"Photo {path}")

    # Planning

    def set_goal(self, pos, yaw, label):
        """Plan to (pos, yaw); returns whether a path was found."""
        self.finish_go_to(False, "replaced by another goal")
        pos = np.array(pos, float)
        z_min, z_max = self.band()
        pos[2] = min(max(pos[2], z_min), z_max)
        self.goal_ = (pos, yaw, label)
        self.hold_until_ = None
        self.get_logger().info(f"Goal {label} ({pos[0]:.2f}, {pos[1]:.2f}, {pos[2]:.2f})")
        self.publish_markers()
        return self.replan()

    def replan(self):
        pose = self.pose()
        if pose is None or self.goal_ is None:
            return False
        if not len(self.obstacles_):
            self.get_logger().warn("Planning with an empty map")
        c = self.cfg_
        t = time.monotonic()
        path, info = plan(self.obstacles_, pose[0], self.goal_[0], free=self.free_,
                          resolution=c["resolution"], safety=c["safety_radius"],
                          comfort=c["comfort_radius"],
                          unseen_cost=c["unseen_cost"] if c["unseen_cost"] > 0 else None,
                          z_cruise=self.floor_ + c["cruise_altitude"],
                          alt_weight=c["altitude_weight"],
                          z_min=self.band()[0], z_max=self.band()[1])
        if path is None:
            if self.mission_:
                self.get_logger().warn(f"No plan to {self.goal_[2]}: {info}")
                self.goal_ = self.path_ = None
                return False
            self.stop(f"no plan: {info}")
            return False
        self.path_, self.progress_ = path, 0
        length = float(np.sum(np.linalg.norm(np.diff(path, axis=0), axis=1)))
        self.get_logger().info(f"Planned {length:.1f} m in {time.monotonic() - t:.2f} s")
        self.publish_path()
        return True

    def stop(self, reason, success=False):
        self.finish_go_to(success, reason)
        if self.goal_ is not None or self.mission_:
            self.get_logger().info(f"Stopping: {reason}")
            self.cmd_pub_.publish(Twist())
            self.active_pub_.publish(Bool(data=False))
        self.goal_, self.path_, self.mission_, self.target_ = None, None, [], None
        self.last_v_, self.last_yaw_rate_ = np.zeros(3), 0.0
        self.publish_path()
        self.publish_markers()

    # Tracking

    def pose(self):
        """(position, yaw, age in s) of base_link in map, or None if missing or stale."""
        return self.pose_.get()

    def control_step(self):
        if self.go_to_ is not None and self.go_to_[0].is_cancel_requested:
            self.stop("cancelled")
        if self.goal_ is None or self.path_ is None:
            return
        c = self.cfg_
        pose = self.pose()
        if pose is None:
            # Hover and wait for VSLAM to relocalize; give up if it doesn't
            self.send(np.zeros(3), 0.0, 0.0, smooth=False)
            self.lost_since_ = self.lost_since_ or time.monotonic()
            if time.monotonic() - self.lost_since_ > c["lost_abort"]:
                self.stop("lost localization")
            return
        self.lost_since_ = None
        # VSLAM poses arrive a few hundred ms late; at 0.3 m/s that is ~10 cm of
        # tracking error, so predict forward with what we last commanded
        pos, yaw, age = pose
        pos = pos + self.last_v_ * age
        yaw = wrap(yaw + self.last_yaw_rate_ * age)

        goal, goal_yaw, label = self.goal_
        to_goal = goal - pos
        if self.go_to_ is not None:
            self.go_to_[0].publish_feedback(
                GoTo.Feedback(distance_remaining=float(np.linalg.norm(to_goal))))
        at_goal = np.linalg.norm(to_goal) < c["goal_tolerance"]
        yaw_err_goal = wrap(goal_yaw - yaw)

        if at_goal and abs(yaw_err_goal) < c["yaw_tolerance"]:
            if not self.mission_:
                self.stop(f"{label} reached", success=True)
                return
            # Hold position for the photo, then move on
            if self.hold_until_ is None:
                self.hold_until_ = time.monotonic() + c["hover_time"]
            if time.monotonic() >= self.hold_until_:
                self.take_photo(self.mission_.pop(0)[0])
                self.next_waypoint()
                return

        if at_goal or self.hold_until_ is not None:
            v = np.clip(to_goal, -0.15, 0.15)
            self.send(v, self.yaw_rate(yaw_err_goal), yaw)
            return

        # Progress only moves forward, so a path that loops near itself isn't skipped
        window = self.path_[self.progress_:self.progress_ + 30]
        d = np.linalg.norm(window - pos, axis=1)
        self.progress_ += int(np.argmin(d))
        if d.min() > c["replan_deviation"]:
            self.get_logger().info("Off the path, replanning")
            self.replan()
            return

        rest = self.path_[self.progress_:]
        seg = np.linalg.norm(np.diff(rest, axis=0), axis=1)
        along = np.cumsum(seg)
        carrot = rest[min(int(np.searchsorted(along, c["lookahead"])), len(rest) - 1)]
        ahead = rest[min(int(np.searchsorted(along, 3 * c["lookahead"])), len(rest) - 1)]
        to_carrot = carrot - pos
        horizontal = math.hypot(to_carrot[0], to_carrot[1])

        yaw_target = math.atan2(to_carrot[1], to_carrot[0]) if horizontal > 0.15 else yaw
        facing_target = False
        if self.target_ is not None and c["face_target_within"] > 0:
            to_target = self.target_ - pos
            if math.hypot(to_target[0], to_target[1]) < c["face_target_within"]:
                facing_target = True
                travel = yaw_target
                yaw_target = math.atan2(to_target[1], to_target[0])
        yaw_err = wrap(yaw_target - yaw)

        # Brake for the goal, slow for corners, and only move while roughly facing forward
        remaining = float(along[-1]) if len(along) else float(np.linalg.norm(to_goal))
        speed = min(c["max_speed"], math.sqrt(2.0 * c["max_accel"] * remaining))
        turn = angle_between(carrot - pos, ahead - carrot)
        speed *= max(0.35, math.cos(min(turn, math.pi / 2)))
        speed = max(c["min_speed"], speed)

        direction = to_carrot / max(np.linalg.norm(to_carrot), 1e-6)
        v = direction * speed
        v[2] = np.clip(to_carrot[2], -c["max_vertical_speed"], c["max_vertical_speed"])
        if facing_target:
            # Slide along the path while facing the target; slower the more sideways
            heading = 0.0 if abs(yaw_err) > c["turn_before_move"] else max(
                0.4, math.cos(wrap(travel - yaw)))
        else:
            heading = 0.0 if abs(yaw_err) > c["turn_before_move"] else max(0.0, math.cos(yaw_err)) ** 2
        v[:2] *= heading
        self.send(v, self.yaw_rate(yaw_err), yaw)

    def yaw_rate(self, err):
        return float(np.clip(1.5 * err, -self.cfg_["max_yaw_rate"], self.cfg_["max_yaw_rate"]))

    def send(self, v, yaw_rate, yaw, smooth=True):
        """World-frame velocity (m/s) and yaw rate (rad/s) to body-frame cmd_vel sticks."""
        c = self.cfg_
        if smooth:
            dv = v - self.last_v_
            limit = c["max_accel"] * DT
            n = np.linalg.norm(dv)
            v = self.last_v_ + (dv * (limit / n) if n > limit else dv)
        self.last_v_, self.last_yaw_rate_ = v, yaw_rate
        cmd = Twist()
        cmd.linear.x = (math.cos(yaw) * v[0] + math.sin(yaw) * v[1]) / c["speed_per_stick"]
        cmd.linear.y = (-math.sin(yaw) * v[0] + math.cos(yaw) * v[1]) / c["speed_per_stick"]
        cmd.linear.z = v[2] / c["speed_per_stick"]
        cmd.angular.z = yaw_rate / c["yaw_rate_per_stick"]
        self.cmd_pub_.publish(cmd)

    # RViz

    def publish_path(self):
        msg = PathMsg()
        msg.header.frame_id = self.cfg_["map_frame"]
        msg.header.stamp = self.get_clock().now().to_msg()
        for x, y, z in (self.path_ if self.path_ is not None else []):
            ps = PoseStamped()
            ps.header = msg.header
            ps.pose.position.x, ps.pose.position.y = float(x), float(y)
            ps.pose.position.z = float(z)
            ps.pose.orientation.w = 1.0
            msg.poses.append(ps)
        self.path_pub_.publish(msg)

    def publish_markers(self):
        frame = self.cfg_["map_frame"]
        markers = MarkerArray(markers=[Marker(action=Marker.DELETEALL)])

        def marker(ns, mid, kind, pos, color, scale, yaw=0.0, text=""):
            m = Marker()
            m.header.frame_id = frame
            m.ns, m.id, m.type, m.action = ns, mid, kind, Marker.ADD
            m.pose.position.x, m.pose.position.y = float(pos[0]), float(pos[1])
            m.pose.position.z = float(pos[2])
            m.pose.orientation.z, m.pose.orientation.w = math.sin(yaw / 2), math.cos(yaw / 2)
            m.scale.x, m.scale.y, m.scale.z = scale
            m.color.r, m.color.g, m.color.b, m.color.a = color
            m.text = text
            markers.markers.append(m)

        for i, (name, (p, yaw)) in enumerate(self.waypoints_.items()):
            marker("waypoints", i, Marker.ARROW, p, (0.1, 0.8, 0.3, 1.0), (0.35, 0.06, 0.06), yaw)
            marker("waypoint_names", i, Marker.TEXT_VIEW_FACING, p + [0, 0, 0.2],
                   (1.0, 1.0, 1.0, 1.0), (0.0, 0.0, 0.15), text=name)
        if self.target_ is not None:
            marker("target", 0, Marker.SPHERE, self.target_, (1.0, 0.2, 0.2, 0.9), (0.12,) * 3)
        if self.goal_ is not None:
            marker("goal", 0, Marker.ARROW, self.goal_[0], (1.0, 0.55, 0.0, 1.0),
                   (0.4, 0.08, 0.08), self.goal_[1])
        self.marker_pub_.publish(markers)


def angle_between(a, b):
    na, nb = np.linalg.norm(a), np.linalg.norm(b)
    if na < 1e-6 or nb < 1e-6:
        return 0.0
    return math.acos(float(np.clip(np.dot(a, b) / (na * nb), -1.0, 1.0)))


def yaw_of(q):
    return math.atan2(2.0 * (q.w * q.z + q.x * q.y), 1.0 - 2.0 * (q.y * q.y + q.z * q.z))


def wrap(a):
    return (a + math.pi) % (2.0 * math.pi) - math.pi


def main(args=None):
    rclpy.init(args=args)
    node = Navigator()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        # If this can't go out, the driver's cmd_vel watchdog hovers the drone anyway
        if node.goal_ is not None and rclpy.ok():
            node.cmd_pub_.publish(Twist())
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
