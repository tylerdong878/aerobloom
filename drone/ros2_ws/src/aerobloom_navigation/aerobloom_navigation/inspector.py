import json
import math
import threading
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import rclpy
import yaml
from aerobloom_interfaces.action import GoTo, InspectPlant
from aerobloom_interfaces.msg import TagDetections, TelloState
from aerobloom_interfaces.srv import StartRecording
from ament_index_python.packages import get_package_share_directory
from geometry_msgs.msg import PoseWithCovarianceStamped, Twist
from rcl_interfaces.msg import ParameterDescriptor, SetParametersResult
from rclpy.action import ActionClient, ActionServer, CancelResponse, GoalResponse
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from rclpy.task import Future
from rclpy.time import Time
from sensor_msgs.msg import PointCloud2
from sensor_msgs_py import point_cloud2
from std_msgs.msg import Bool, Empty, String
from std_srvs.srv import Trigger

from .drone_pose import DronePose
from .navigator import MAPS_DIR, wrap
from .pattern import aimed, in_map, lift, square
from .planner import DistanceMap

# Every value here can be set in aerobloom_bringup/config/inspection.yaml
DEFAULTS = {
    "tag_roles_file": "",            # default: aerobloom_bringup/config/tag_roles.yaml
    "map_name": "scratch",           # for the dock waypoint, maps_dir/map_name/waypoints.yaml
    "maps_dir": str(MAPS_DIR),
    "map_topic": "/map_static/octomap_occupied_space",
    "map_frame": "map",
    "base_frame": "base_link",
    "dock_waypoint": "home",         # without it, returns to where the inspection started
    "takeoff_if_landed": True,
    "localization_topic": "",        # rtabmap_msgs/Info (/rtabmap/info): before flying off,
                                     # wait for RTAB-Map to localize on the map; "" skips it
    "localization_fix_topic": "",    # geometry_msgs/PoseWithCovarianceStamped (the localizer's
                                     # /localization/fix): any fix counts as localized
    "localization_max_age": 30.0,    # s since its last localization
    "recorder_required": True,       # false: fly the inspection without video (testing)
    "on_failure": "home",            # home: fly back and land; hover: stay for teleop
    "skip_to": "",                   # testing: VERIFY_TAG or ALIGN (start in front of the
                                     # tag), or PATTERN (fly the square right here)
    "min_battery": 20,               # %; below this it stops and flies home
    "landed_tof_cm": 15,             # the ToF reads 10 on the ground
    "pose_timeout": 1.0,
    "height_source": "tello",        # as the navigator's; see drone_pose.py
    "takeoff_height": 0.0,
    "lost_abort": 5.0,               # s without a VSLAM pose before giving up
    "speed_per_stick": 1.0,          # same as the navigator
    "yaw_rate_per_stick": 1.5,
    "standoff_distance": 0.8,        # m in front of the tag
    "standoff_height": 0.1,          # m above it, from the navigator; ALIGN then centres it
    "verify.detections": 5,          # consecutive fresh sightings of the right tag
    "verify.max_age": 0.5,           # s; older detections don't count
    "verify.search_after": 5.0,      # s without the tag before yawing to look for it
    "verify.search_deg": 30.0,       # look this far each way
    "verify.search_rate": 0.3,       # rad/s
    "align.gain": 0.6,               # m/s per m of error
    "align.yaw_gain": 1.2,
    "align.max_speed": 0.12,
    "align.max_yaw_rate": 0.4,
    "align.tolerance": 0.06,         # m off centre
    "align.distance_tolerance": 0.1,
    "align.angle_tolerance_deg": 12.0,
    "align.hold": 1.0,               # s inside the tolerances before filming
    "pattern.side_cm": 40.0,
    "pattern.speed_cm_s": 15.0,
    "pattern.dwell_s": 1.5,
    "pattern.sequence": ["right", "down", "left", "up"],
    "pattern.centered": True,
    "pattern.tolerance_cm": 6.0,     # a corner counts as reached this close
    "pattern.leg_timeout_s": 10.0,   # move on to the next corner after this long
    "pattern.min_tof_cm": 50.0,      # lowest allowed height over whatever is below
    "pattern.max_lift_cm": 20.0,     # raise the square up to this much to keep min_tof_cm
    "pattern.clearance": 0.25,       # m from obstacles along the whole square
    "timeout.takeoff": 40.0,         # s per state
    "timeout.navigate": 180.0,
    "timeout.verify_tag": 20.0,
    "timeout.align": 20.0,
    "timeout.record_start": 5.0,
    "timeout.pattern": 60.0,
    "timeout.record_stop": 10.0,
    "timeout.return_to_dock": 180.0,
    "timeout.land": 15.0,
    "timeout.deliver": 5.0,
}

STATES = ("TAKEOFF", "NAVIGATE", "VERIFY_TAG", "ALIGN", "RECORD_START", "PATTERN",
          "RECORD_STOP", "RETURN_TO_DOCK", "LAND", "DELIVER")
DT = 0.1


NO_TOF = 6553   # the Tello's ToF when it has no reading (landed)


class Inspector(Node):
    """Inspects one plant: flies to its AprilTag, checks it is the right tag, films the
    plant while flying a small square in front of it, taking a photo head-on and at each
    corner, then flies back to the dock and lands. The tag finds the plant; the plant's
    aim_cm in tag_roles.yaml ([right, up] from the tag's centre to the plant's) moves the
    photos and the square onto the plant itself.

        inspect_plant    InspectPlant action; plant_id as in tag_roles.yaml

    States, each with a timeout:
        TAKEOFF          first check what would otherwise only fail in the air (the Tello,
                         navigator and recorder are up, the tag is on the map, the square
                         can keep its height over the floor), then take off if landed and
                         wait for VSLAM, and for RTAB-Map to have localized on the map
                         recently (localization_topic); if it doesn't, land back on the
                         dock (or hover for teleop if teleop took off)
        NAVIGATE         navigator's nav/go_to to a standoff in front of the tag's face
        VERIFY_TAG       N fresh sightings in a row of the right ID; yaw +-30 deg to look
                         for it if it doesn't show up; never films the wrong tag
        ALIGN            servo on the tag: centred, at standoff distance, square to it
        RECORD_START     check the square is clear of the map and high enough (raising it
                         up to pattern.max_lift_cm if not), then video_recorder's
                         record/start
        PATTERN          to the plant's centre (aim_cm), then the square around it, closed
                         loop on the VSLAM pose, dwelling at the centre and each corner and
                         taking a record/snapshot halfway through each dwell
        RECORD_STOP      record/stop
        RETURN_TO_DOCK   nav/go_to the dock waypoint
        LAND, DELIVER    (uploading the photos is the bridge's job, after landing)

    Only one node moves the drone at a time: the navigator during NAVIGATE and
    RETURN_TO_DOCK, this node (cmd_vel at 10 Hz, which also keeps the Tello from
    auto-landing) the rest of the time. inspection/active tells teleop to stay out of it
    and the navigator to refuse other goals. Teleop's movement keys (nav/cancel) and
    cancelling the action stop it and hover for teleop. Other failures (timeouts, no
    path, lost tag, lost localization) fly home and land, or hover with on_failure: hover;
    low battery always flies home.
    tello/command emergency always goes straight to the drone.
    """

    def __init__(self):
        super().__init__("inspector")
        dynamic = ParameterDescriptor(dynamic_typing=True)
        for name, default in DEFAULTS.items():
            self.declare_parameter(name, default, dynamic)
        self.cfg_ = {name: self.get_parameter(name).value for name in DEFAULTS}
        self.add_on_set_parameters_callback(self.on_set_parameters)
        roles = self.cfg_["tag_roles_file"] or str(
            Path(get_package_share_directory("aerobloom_bringup")) / "config" / "tag_roles.yaml")
        self.roles_ = yaml.safe_load(Path(roles).read_text()) or {}

        self.pose_ = DronePose(self, self.cfg_)

        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL,
                             reliability=ReliabilityPolicy.RELIABLE)
        self.create_subscription(PointCloud2, self.cfg_["map_topic"], self.map_callback, latched)
        self.create_subscription(TelloState, "tello/state", self.state_callback, 10)
        self.create_subscription(TagDetections, "tags/detections", self.tags_callback, 10)
        self.create_subscription(Empty, "nav/cancel", self.cancel_callback, 10)
        self.localized_at_ = None        # monotonic time RTAB-Map last localized on the map
        if self.cfg_["localization_topic"]:
            # Imported here: the sim and the dry run have no RTAB-Map
            from rtabmap_msgs.msg import Info
            self.create_subscription(Info, self.cfg_["localization_topic"],
                                     self.info_callback, 10)
        if self.cfg_["localization_fix_topic"]:
            self.create_subscription(PoseWithCovarianceStamped, self.cfg_["localization_fix_topic"],
                                     self.fix_callback, 10)
        self.cmd_pub_ =self.create_publisher(Twist, "cmd_vel", 10)
        self.command_pub_ = self.create_publisher(String, "tello/command", 10)
        self.active_pub_ = self.create_publisher(Bool, "inspection/active", 10)
        self.go_to_ = ActionClient(self, GoTo, "nav/go_to")
        self.record_start_ = self.create_client(StartRecording, "record/start")
        self.record_stop_ = self.create_client(Trigger, "record/stop")
        self.snapshot_ = self.create_client(Trigger, "record/snapshot")
        self.server_ = ActionServer(
            self, InspectPlant, "inspect_plant", self.execute,
            goal_callback=self.goal_callback,
            cancel_callback=lambda _: CancelResponse.ACCEPT)

        self.obstacles_ = np.empty((0, 3))
        self.tello_ = None               # (TelloState, monotonic time)
        self.state_ = "IDLE"
        self.token_ = 0                  # bumped on every state change; stale callbacks check it
        # Action and service results arrive as executor tasks, outside the node's callback
        # group, so state changes and the loop must not interleave
        self.lock_ = threading.RLock()
        self.handle_ = None
        self.reset()

        self.create_timer(DT, self.step)
        self.create_timer(0.5, self.heartbeat)
        self.get_logger().info(
            f"Ready. Plants: {', '.join(self.roles_.get('plants') or {}) or 'none'}")

    def reset(self):
        self.plant_, self.tag_ = None, None
        self.tag_seen_ = None            # (TagDetection, monotonic time) of the target tag
        self.count_, self.others_ = 0, set()  # VERIFY_TAG's; tags_callback can run first
        self.done_ = None
        self.error_ = ""
        self.video_path_ = ""
        self.photos_ = []
        self.recording_ = False
        self.dock_ = None
        self.go_to_handle_ = None
        self.progress_ = 0.0

    def cfg(self, name):
        return self.cfg_[name]

    def on_set_parameters(self, params):
        for p in params:
            if p.name in self.cfg_:
                self.cfg_[p.name] = p.value
        return SetParametersResult(successful=True)

    # Action

    def goal_callback(self, _):
        if self.state_ != "IDLE":
            self.get_logger().warn(f"Busy ({self.state_}), rejecting inspection")
            return GoalResponse.REJECT
        return GoalResponse.ACCEPT

    async def execute(self, handle):
        plant = handle.request.plant_id
        role = (self.roles_.get("plants") or {}).get(plant)
        if role is None:
            handle.abort()
            return InspectPlant.Result(error=f"Unknown plant '{plant}' (see tag_roles.yaml)")
        self.reset()
        self.handle_, self.plant_, self.tag_ = handle, plant, int(role["tag"])
        self.aim_ = [v / 100.0 for v in role.get("aim_cm") or (0.0, 0.0)]
        self.started_ = datetime.now()
        self.done_ = Future()
        self.get_logger().info(f"Inspecting {plant} (tag {self.tag_})")
        self.enter("TAKEOFF")
        result = await self.done_
        if result.success:
            handle.succeed()
        elif handle.is_cancel_requested:
            handle.canceled()
        else:
            handle.abort()
        return result

    def heartbeat(self):
        active = self.state_ != "IDLE"
        self.active_pub_.publish(Bool(data=active))
        if active and self.handle_ is not None:
            self.handle_.publish_feedback(
                InspectPlant.Feedback(state=self.state_, progress=float(self.progress_)))

    def enter(self, state):
        with self.lock_:
            self.enter_locked(state)

    def enter_locked(self, state):
        self.token_ += 1
        self.state_, self.since_ = state, time.monotonic()
        self.progress_ = STATES.index(state) / len(STATES)
        self.get_logger().info(f"-> {state}")
        enter = getattr(self, f"enter_{state.lower()}", None)
        if enter is not None:
            enter()

    def finish(self):
        with self.lock_:
            self.finish_locked()

    def finish_locked(self):
        self.token_ += 1
        success = not self.error_
        if success:
            self.get_logger().info(f"Inspected {self.plant_}: {self.video_path_ or 'no video'}, "
                                   f"{len(self.photos_)} photos")
        self.state_ = "IDLE"
        done, self.done_, self.handle_ = self.done_, None, None
        done.set_result(InspectPlant.Result(
            success=success, video_path=self.video_path_, photos=list(self.photos_),
            error=self.error_))

    def abort(self, reason, home=True, force_home=False):
        """Stop the inspection, then fly back and land (on_failure: home), or hover."""
        with self.lock_:
            self.abort_locked(reason, home, force_home)

    def abort_locked(self, reason, home, force_home):
        if self.state_ == "IDLE":
            return
        self.get_logger().error(f"Inspection stopped in {self.state_}: {reason}")
        self.error_ = self.error_ or f"{self.state_}: {reason}"
        if self.recording_:
            self.stop_recording(lambda: None)
        self.cancel_go_to()
        self.hover()
        home = force_home or (home and self.cfg("on_failure") == "home")
        if home and self.flying() and self.state_ not in ("RETURN_TO_DOCK", "LAND", "DELIVER"):
            self.enter("RETURN_TO_DOCK")
        else:
            self.finish()

    def cancel_callback(self, _):
        if self.state_ != "IDLE":
            self.abort("cancelled from teleop", home=False)

    # Inputs

    def map_callback(self, msg):
        self.obstacles_ = point_cloud2.read_points_numpy(msg, field_names=("x", "y", "z"))
        if len(self.obstacles_) > 100:
            self.pose_.floor = float(np.percentile(self.obstacles_[:, 2], 2))

    def state_callback(self, msg):
        self.tello_ = (msg, time.monotonic())

    def tags_callback(self, msg):
        if self.tag_ is None:
            return
        tag = next((t for t in msg.tags if t.id == self.tag_), None)
        fresh = self.age(msg.header.stamp) < self.cfg("verify.max_age")
        if tag is not None and fresh:
            self.tag_seen_ = (tag, time.monotonic())
        if self.state_ != "VERIFY_TAG":
            return
        if tag is not None and fresh:
            self.count_ += 1
        else:
            self.count_ = 0
            others = {t.id for t in msg.tags} - self.others_
            if others:
                self.others_ |= others
                self.get_logger().warn(
                    f"Seeing tag {', '.join(map(str, sorted(others)))}, not {self.tag_}")

    def info_callback(self, msg):
        # Non-zero only when this update matched the map and RTAB-Map accepted it: a loop
        # closure or a nearby node. A mapped tag seen again sets landmark_id even when the
        # localization it gave was then rejected, so it counts only with nothing rejected
        # (RTAB-Map's own test for resetting Loop/Distance_since_last_loc). Odometry alone
        # (and after a reset) doesn't count: it drifts from the map.
        tag = getattr(msg, "landmark_id", 0) and stat(msg, "Loop/RejectedHypothesis/") == 0
        if msg.loop_closure_id or msg.proximity_detection_id or tag:
            self.localized_at_ = time.monotonic()

    def fix_callback(self, _msg):
        self.localized_at_ = time.monotonic()

    def localized(self):
        """Localized on the map within localization_max_age, or isn't asked."""
        if not self.cfg("localization_topic") and not self.cfg("localization_fix_topic"):
            return True
        return (self.localized_at_ is not None
                and time.monotonic() - self.localized_at_ < self.cfg("localization_max_age"))

    def age(self, stamp):
        return (self.get_clock().now() - Time.from_msg(stamp)).nanoseconds * 1e-9

    def tag(self):
        """The target tag's latest detection if it is fresh, else None."""
        if self.tag_seen_ and time.monotonic() - self.tag_seen_[1] < self.cfg("verify.max_age"):
            return self.tag_seen_[0]
        return None

    def flying(self):
        # Landed, the real Tello's ToF reads 6553 (no reading), the sim's 10
        return (self.tello_ is not None
                and self.cfg("landed_tof_cm") < self.tello_[0].tof < NO_TOF)

    def pose(self):
        """(position, yaw, age in s) of base_link in map, or None if missing or stale."""
        return self.pose_.get()

    # Main loop

    def step(self):
        with self.lock_:
            self.step_locked()

    def step_locked(self):
        if self.state_ == "IDLE":
            return
        if self.handle_ is not None and self.handle_.is_cancel_requested:
            self.abort("cancelled", home=False)
            return
        if (self.tello_ is not None and self.tello_[0].bat < self.cfg("min_battery")
                and self.state_ not in ("RETURN_TO_DOCK", "LAND", "DELIVER")):
            self.abort(f"battery {self.tello_[0].bat}%", force_home=True)
            return
        if time.monotonic() - self.since_ > self.cfg(f"timeout.{self.state_.lower()}"):
            self.timed_out()
            return
        run = getattr(self, f"step_{self.state_.lower()}", None)
        if run is not None:
            run()

    def timed_out(self):
        if self.state_ == "ALIGN" and self.tag() is not None:
            self.get_logger().warn("Couldn't line up exactly, filming from here")
            self.enter("RECORD_START")
            return
        if self.state_ == "TAKEOFF" and self.flying():
            # Up but not localized: flying anywhere, even home, would trust a pose that may
            # be wrong
            why = "no VSLAM pose" if self.pose() is None else (
                f"it hasn't localized on the map in {self.cfg('localization_max_age'):.0f} s")
            if self.takeoff_sent_:
                # It took off from the dock and only hovered since, so land back on it
                self.get_logger().error(f"Inspection stopped in TAKEOFF: {why}, landing")
                self.error_ = f"TAKEOFF: {why}; landed where it took off"
                self.enter("LAND")
            else:
                self.abort(f"{why}: fly it where it sees the map, check RViz, try again",
                           home=False)
            return
        self.abort("timed out")

    # States

    def enter_takeoff(self):
        self.takeoff_sent_ = False
        self.checked_ = False
        self.waiting_ = False

    def step_takeoff(self):
        if not self.checked_:
            if self.flying():
                self.hover()
            problem = self.preflight()
            if problem:
                # Nodes launched together may take a moment to show up
                if time.monotonic() - self.since_ > 3.0:
                    self.abort(problem, home=False)
                return
            self.checked_ = True
        if self.tello_ is None or time.monotonic() - self.tello_[1] > 2.0:
            if time.monotonic() - self.since_ > 3.0:
                self.abort("no tello/state (is camera_feed running?)")
            return
        if not self.flying():
            if not self.cfg("takeoff_if_landed"):
                self.abort("the drone is on the ground")
            elif not self.takeoff_sent_:
                self.command_pub_.publish(String(data="takeoff"))
                self.takeoff_sent_ = True
            return
        self.hover()
        pose = self.pose()
        if pose is None:
            return
        if not self.localized():
            if not self.waiting_:
                self.waiting_ = True
                self.get_logger().info("Waiting to localize on the map: it needs to see "
                                       "something mapped or a tag, or a 2D Pose Estimate in RViz")
            return
        self.dock_ = self.dock_pose(pose)
        skip = self.cfg("skip_to").upper()
        first = {"": "NAVIGATE", "VERIFY_TAG": "VERIFY_TAG", "ALIGN": "ALIGN",
                 "PATTERN": "RECORD_START"}.get(skip)
        if first is None:
            self.abort(f"skip_to must be VERIFY_TAG, ALIGN or PATTERN, not '{skip}'", home=False)
            return
        if skip:
            self.get_logger().warn(f"skip_to {skip}: starting at {first}")
        self.enter(first)

    def preflight(self):
        """Why the inspection can't start, or '': what would otherwise only fail once the
        drone is in the air, checked before it takes off."""
        c = self.cfg_
        if self.tello_ is None or time.monotonic() - self.tello_[1] > 2.0:
            return "no tello/state (is camera_feed running?)"
        if not self.go_to_.server_is_ready():
            return "navigator isn't running (nav/go_to)"
        if c["recorder_required"] and not self.record_start_.service_is_ready():
            return "video_recorder isn't running (record/start)"
        if c["skip_to"]:
            return ""
        if self.pose_.floor is None:
            return f"no map on {c['map_topic']} yet"
        try:
            tf = self.pose_.tf_.lookup_transform(c["map_frame"], f"tag_{self.tag_}", Time())
        except Exception:
            return (f"tag {self.tag_} isn't on map '{c['map_name']}' (its tag_poses.yaml): "
                    "scan it in and run export_map again")
        return self.too_low(tf.transform.translation.z)

    def too_low(self, tag_z):
        """'' if the square in front of the tag can keep pattern.min_tof_cm above the floor
        (raised by up to pattern.max_lift_cm), else what to change. An estimate from the
        tag's height on the map, since ALIGN levels the camera with the tag; RECORD_START
        checks again with the ToF."""
        floor = self.pose_.floor
        lowest = tag_z + min(offset[1] for offset, _ in self.pattern_offsets())
        min_h = self.cfg("pattern.min_tof_cm") / 100.0
        up = lift(lowest, floor, min_h, self.cfg("pattern.max_lift_cm") / 100.0)
        if up is None:
            # The aim that needs no lift at all
            need = math.ceil((self.aim_[1] + min_h - (lowest - floor)) * 100.0 - 1e-6)
            return (f"tag {self.tag_} is {(tag_z - floor) * 100:.0f} cm above the floor, so the "
                    f"square would come down to {(lowest - floor) * 100:.0f} cm, and it keeps "
                    f"{min_h * 100:.0f} cm (pattern.min_tof_cm). Mount the tag higher, or set "
                    f"aim_cm: [{self.aim_[0] * 100:.0f}, {need}] on {self.plant_} in "
                    "tag_roles.yaml")
        if up > 0:
            self.get_logger().info(f"The square will fly {up * 100:.0f} cm higher than aimed, "
                                   f"to keep {min_h * 100:.0f} cm above the floor")
        return ""

    def pattern_offsets(self):
        """The square as (right, up) offsets from where ALIGN leaves the drone."""
        c = self.cfg_
        return aimed(square(c["pattern.side_cm"] / 100.0, list(c["pattern.sequence"]),
                            c["pattern.centered"]), self.aim_)

    def enter_navigate(self):
        try:
            tf = self.pose_.tf_.lookup_transform(
                self.cfg("map_frame"), f"tag_{self.tag_}", Time())
        except Exception:
            self.abort(f"tag {self.tag_} isn't on the map (tag_poses.yaml)")
            return
        goal = GoTo.Goal(standoff=True, standoff_distance=float(self.cfg("standoff_distance")),
                         standoff_height=float(self.cfg("standoff_height")))
        goal.target.header.frame_id = self.cfg("map_frame")
        t = tf.transform.translation
        goal.target.pose.position.x, goal.target.pose.position.y = t.x, t.y
        goal.target.pose.position.z = t.z
        goal.target.pose.orientation = tf.transform.rotation
        self.send_go_to(goal, lambda: self.enter("VERIFY_TAG"))

    def enter_verify_tag(self):
        self.count_, self.others_ = 0, set()
        self.search_ = None
        pose = self.pose()
        self.yaw0_ = pose[1] if pose else None

    def step_verify_tag(self):
        if self.count_ >= self.cfg("verify.detections"):
            self.get_logger().info(f"Tag {self.tag_} confirmed")
            self.enter("ALIGN")
            return
        pose = self.pose()
        if self.search_ is None and time.monotonic() - self.since_ > self.cfg("verify.search_after"):
            if pose is None or self.yaw0_ is None:
                self.abort(f"tag {self.tag_} not seen, and no pose to search with")
                return
            s = math.radians(self.cfg("verify.search_deg"))
            self.search_ = [self.yaw0_ + s, self.yaw0_ - s, self.yaw0_]
            self.get_logger().info(f"Tag {self.tag_} not seen, looking around")
        if self.search_ is None or pose is None:
            self.hover()
            return
        if not self.search_:
            self.abort(f"tag {self.tag_} not seen")
            return
        err = wrap(self.search_[0] - pose[1])
        if abs(err) < math.radians(3):
            self.search_.pop(0)
        rate = self.cfg("verify.search_rate")
        self.send(np.zeros(3), float(np.clip(1.5 * err, -rate, rate)), pose[1])

    def enter_align(self):
        self.aligned_since_ = None
        pose = self.pose()
        self.local_ = self.local_map(pose[0]) if pose else None
        self.held_back_ = False

    def step_align(self):
        tag = self.tag()
        if tag is None:
            self.hover()
            self.aligned_since_ = None
            return
        c = self.cfg_
        t, q = tag.pose.position, tag.pose.orientation
        # Camera frame: x right, y down, z forward. The tag's z axis (its face normal) points
        # back at the camera when square to it; angle > 0 means the face looks to our right.
        nx = 2.0 * (q.x * q.z + q.w * q.y)
        nz = 1.0 - 2.0 * (q.x * q.x + q.y * q.y)
        angle = math.atan2(nx, -nz)
        bearing = math.atan2(t.x, t.z)
        distance = c["standoff_distance"]
        limit = c["align.max_speed"]

        cmd = Twist()
        cmd.linear.x = clip(c["align.gain"] * (t.z - distance), limit)
        # Slide sideways onto the tag's axis while yaw keeps it centred
        cmd.linear.y = clip(-c["align.gain"] * distance * math.sin(angle), limit)
        cmd.linear.z = clip(-c["align.gain"] * t.y, limit)
        cmd.angular.z = clip(-c["align.yaw_gain"] * bearing, c["align.max_yaw_rate"])
        self.keep_clear(cmd)
        self.publish_body(cmd)

        ok = (abs(t.x) < c["align.tolerance"] and abs(t.y) < c["align.tolerance"]
              and abs(t.z - distance) < c["align.distance_tolerance"]
              and abs(math.degrees(angle)) < c["align.angle_tolerance_deg"])
        if not ok:
            self.aligned_since_ = None
        elif self.aligned_since_ is None:
            self.aligned_since_ = time.monotonic()
        elif time.monotonic() - self.aligned_since_ > c["align.hold"]:
            self.enter("RECORD_START")

    def keep_clear(self, cmd):
        """The tag knows nothing of the map: don't let lining up on it drift towards
        something the planner kept away from. Turning on the spot is always fine."""
        pose = self.pose()
        if self.local_ is None or pose is None:
            return
        pos, yaw, _ = pose
        v = np.array([math.cos(yaw) * cmd.linear.x - math.sin(yaw) * cmd.linear.y,
                      math.sin(yaw) * cmd.linear.x + math.cos(yaw) * cmd.linear.y, cmd.linear.z])
        ahead = pos + v * 1.0
        here, there = self.local_.clearance(pos), self.local_.clearance(ahead)
        if there < self.cfg("pattern.clearance") and there < here:
            cmd.linear.x = cmd.linear.y = cmd.linear.z = 0.0
            if not self.held_back_:
                self.held_back_ = True
                self.get_logger().warn("Lining up would get too close to the map, only turning")

    def local_map(self, centre, radius=2.0):
        """Distance field of the map around centre, or None without a map."""
        if not len(self.obstacles_):
            self.get_logger().warn("No map, can't keep clear of obstacles near the plant")
            return None
        lo, hi = centre - radius, centre + radius
        near = self.obstacles_[np.all((self.obstacles_ >= lo) & (self.obstacles_ <= hi), axis=1)]
        return DistanceMap(near, np.array([lo, hi]), 0.05, 0.0, lo[2], hi[2])

    def enter_record_start(self):
        self.hover()
        pose = self.pose()
        if pose is None:
            self.abort("no pose to place the pattern")
            return
        c = self.cfg_
        offsets = self.pattern_offsets()
        points = in_map([o for o, _ in offsets], pose[0], pose[1])
        self.lift_ = 0.0
        tof = self.tello_[0].tof if self.tello_ else None
        if tof is not None and tof < NO_TOF:
            # Keep min_tof_cm above the ground under the drone, as its ToF measures it
            up = lift(points[:, 2].min(), pose[0][2] - tof / 100.0,
                      c["pattern.min_tof_cm"] / 100.0, c["pattern.max_lift_cm"] / 100.0)
            if up is None:
                drop = pose[0][2] - points[:, 2].min()
                self.abort(f"too low for the pattern: ToF {tof} cm, it goes {drop * 100:.0f} cm "
                           f"down, minimum {c['pattern.min_tof_cm']:.0f} cm (raise aim_cm in "
                           "tag_roles.yaml)")
                return
            if up > 0:
                self.get_logger().warn(f"Raising the square {up * 100:.0f} cm to keep "
                                       f"{c['pattern.min_tof_cm']:.0f} cm above the ground")
                points[:, 2] += up
                self.lift_ = up
        self.pattern_ = [(p, dwell) for p, (_, dwell) in zip(points, offsets)]
        # One photo at the centre and per corner: a closed square ends on the corner it
        # started from
        self.photo_legs_ = {i for i, (p, dwell) in enumerate(self.pattern_) if dwell and not any(
            np.allclose(p, q, atol=0.01) for q, _ in self.pattern_[:i])}
        self.pattern_yaw_ = pose[1]

        blocked =self.pattern_blocked(np.vstack([pose[0], points]))
        if blocked:
            self.abort(blocked)
            return

        if not self.record_start_.service_is_ready():
            if c["recorder_required"]:
                self.abort("video_recorder isn't running (record/start)")
                return
            self.get_logger().warn("No video_recorder, flying the pattern without video")
            self.enter("PATTERN")
            return
        metadata = {"plant_id": self.plant_, "tag": self.tag_, "map": c["map_name"],
                    "started": self.started_.isoformat(timespec="seconds"),
                    "aim_cm": [v * 100.0 for v in self.aim_],
                    "lift_cm": round(self.lift_ * 100.0, 1),
                    "pattern": {k.split(".", 1)[1]: (list(v) if k.endswith("sequence") else v)
                                for k, v in c.items() if k.startswith("pattern.")}}
        token = self.token_
        future = self.record_start_.call_async(
            StartRecording.Request(name=self.plant_, metadata=json.dumps(metadata)))

        def started(f):
            res = f.result()
            if token != self.token_:
                if res.success:
                    self.record_stop_.call_async(Trigger.Request())  # stopped meanwhile
                return
            if not res.success:
                self.abort(f"recorder: {res.message}")
                return
            self.recording_, self.video_path_ = True, res.path
            self.enter("PATTERN")
        future.add_done_callback(started)

    def step_record_start(self):
        self.hover()

    def pattern_blocked(self, points):
        """Why the square can't be flown here, or '' if it can."""
        dmap = self.local_map(points.mean(axis=0))
        if dmap is None:
            return ""
        clearance = self.cfg("pattern.clearance")
        for a, b in zip(points[:-1], points[1:]):
            if not dmap.segment_free(a, b, clearance):
                return (f"pattern passes within {clearance} m of the map near "
                        f"({b[0]:.2f}, {b[1]:.2f}, {b[2]:.2f})")
        return ""

    def take_photo(self):
        """record/snapshot. A missing photo is logged, not a reason to abort."""
        if not self.snapshot_.service_is_ready():
            self.get_logger().warn("No record/snapshot, no photo")
            return

        def taken(f):
            res = f.result()
            if res.success:
                self.photos_.append(res.message)
            else:
                self.get_logger().warn(f"No photo: {res.message}")
        self.snapshot_.call_async(Trigger.Request()).add_done_callback(taken)

    def enter_pattern(self):
        self.leg_, self.leg_since_ = 0, time.monotonic()
        self.dwell_until_ = None
        self.photo_at_ = None
        self.lost_since_ = None
        self.last_v_ = np.zeros(3)

    def step_pattern(self):
        c = self.cfg_
        pose = self.pose()
        if pose is None:
            self.hover()
            self.lost_since_ = self.lost_since_ or time.monotonic()
            if time.monotonic() - self.lost_since_ > c["lost_abort"]:
                self.abort("lost localization")
            return
        self.lost_since_ = None
        pos, yaw, age = pose
        pos = pos + self.last_v_ * age

        target, dwell = self.pattern_[self.leg_]
        err = target - pos
        dist = float(np.linalg.norm(err))
        speed = c["pattern.speed_cm_s"] / 100.0
        if dist < c["pattern.tolerance_cm"] / 100.0 or self.dwell_until_ is not None:
            if self.dwell_until_ is None:
                self.dwell_until_ = time.monotonic() + (c["pattern.dwell_s"] if dwell else 0.0)
                if self.recording_ and self.leg_ in self.photo_legs_:
                    # Halfway through the dwell, once the drone has settled
                    self.photo_at_ = time.monotonic() + c["pattern.dwell_s"] / 2
            v = np.clip(err, -0.08, 0.08)
            if self.photo_at_ is not None and time.monotonic() >= self.photo_at_:
                self.photo_at_ = None
                self.take_photo()
            if time.monotonic() >= self.dwell_until_:
                self.next_leg()
        elif time.monotonic() - self.leg_since_ > c["pattern.leg_timeout_s"]:
            self.get_logger().warn(f"Corner {self.leg_} not reached ({dist * 100:.0f} cm off)")
            v = np.zeros(3)
            self.next_leg()
        else:
            # Slow down over the last 10 cm; below ~8 cm/s the Tello doesn't move at all
            v = err / dist * max(0.08, min(speed, speed * dist / 0.1))
        self.progress_ = (STATES.index("PATTERN") + self.leg_ / len(self.pattern_)) / len(STATES)
        if self.state_ == "PATTERN":
            self.last_v_ = v
            self.send(v, float(np.clip(1.5 * wrap(self.pattern_yaw_ - yaw), -0.4, 0.4)), yaw)

    def next_leg(self):
        self.leg_ += 1
        self.leg_since_, self.dwell_until_, self.photo_at_ = time.monotonic(), None, None
        if self.leg_ >= len(self.pattern_):
            self.hover()
            self.enter("RECORD_STOP")

    def enter_record_stop(self):
        if not self.recording_:
            self.enter("RETURN_TO_DOCK")
            return
        token = self.token_
        self.stop_recording(lambda: token == self.token_ and self.enter("RETURN_TO_DOCK"))

    def step_record_stop(self):
        self.hover()

    def stop_recording(self, then):
        self.recording_ = False

        def stopped(f):
            res = f.result()
            if res.success:
                self.video_path_ = res.message
                self.get_logger().info(f"Video {res.message}")
            else:
                self.get_logger().error(f"record/stop: {res.message}")
            then()
        self.record_stop_.call_async(Trigger.Request()).add_done_callback(stopped)

    def enter_return_to_dock(self):
        if self.dock_ is None:
            self.abort("no dock pose", home=False)
            return
        pos, yaw = self.dock_
        goal = GoTo.Goal()
        goal.target.header.frame_id = self.cfg("map_frame")
        goal.target.pose.position.x, goal.target.pose.position.y = float(pos[0]), float(pos[1])
        goal.target.pose.position.z = float(pos[2])
        goal.target.pose.orientation.z = math.sin(yaw / 2)
        goal.target.pose.orientation.w = math.cos(yaw / 2)
        self.send_go_to(goal, lambda: self.enter("LAND"))

    def dock_pose(self, pose):
        """The dock waypoint if this map has one, else where the inspection started."""
        path = Path(self.cfg("maps_dir")) / self.cfg("map_name") / "waypoints.yaml"
        name = self.cfg("dock_waypoint")
        if path.exists():
            w = ((yaml.safe_load(path.read_text()) or {}).get("waypoints") or {}).get(name)
            if w:
                return np.array([w["x"], w["y"], w["z"]]), float(w["yaw"])
        self.get_logger().warn(f"No '{name}' waypoint on this map, the dock is right here")
        return pose[0], pose[1]

    def enter_land(self):
        self.command_pub_.publish(String(data="land"))

    def step_land(self):
        if not self.flying():
            self.enter("DELIVER")

    def enter_deliver(self):
        # The bridge uploads finished videos once it sees them (step D)
        self.finish()

    # Commands

    def send_go_to(self, goal, then):
        """nav/go_to, then `then()` on success; abort on failure."""
        if not self.go_to_.server_is_ready():
            self.abort("navigator isn't running (nav/go_to)")
            return
        token = self.token_
        start = None

        def feedback(msg):
            nonlocal start
            if token != self.token_:
                return
            d = msg.feedback.distance_remaining
            start = start or max(d, 1e-3)
            i = STATES.index(self.state_)
            self.progress_ = (i + min(1.0, max(0.0, 1.0 - d / start))) / len(STATES)

        def accepted(f):
            handle = f.result()
            if token != self.token_:
                if handle.accepted:
                    handle.cancel_goal_async()
                return
            if not handle.accepted:
                self.abort("navigator rejected the goal")
                return
            self.go_to_handle_ = handle
            handle.get_result_async().add_done_callback(finished)

        def finished(f):
            if token != self.token_:
                return
            self.go_to_handle_ = None
            res = f.result().result
            if res.success:
                then()
            else:
                self.abort(f"navigation: {res.message}", home="cancel" not in res.message)

        self.go_to_.send_goal_async(goal, feedback_callback=feedback).add_done_callback(accepted)

    def cancel_go_to(self):
        if self.go_to_handle_ is not None:
            self.go_to_handle_.cancel_goal_async()
            self.go_to_handle_ = None

    def hover(self):
        self.cmd_pub_.publish(Twist())

    def send(self, v, yaw_rate, yaw):
        """World-frame velocity (m/s) and yaw rate (rad/s) to body-frame sticks."""
        cmd = Twist()
        cmd.linear.x = math.cos(yaw) * v[0] + math.sin(yaw) * v[1]
        cmd.linear.y = -math.sin(yaw) * v[0] + math.cos(yaw) * v[1]
        cmd.linear.z = float(v[2])
        cmd.angular.z = yaw_rate
        self.publish_body(cmd)

    def publish_body(self, cmd):
        """Body-frame Twist in m/s and rad/s to cmd_vel sticks."""
        s, r = self.cfg("speed_per_stick"), self.cfg("yaw_rate_per_stick")
        cmd.linear.x, cmd.linear.y, cmd.linear.z = (
            cmd.linear.x / s, cmd.linear.y / s, cmd.linear.z / s)
        cmd.angular.z /= r
        self.cmd_pub_.publish(cmd)


def clip(v, limit):
    return float(np.clip(v, -limit, limit))


def stat(info, name):
    """A statistic from an rtabmap_msgs/Info (Rtabmap/PublishStats, on by default), or
    None if it isn't there."""
    for key, value in zip(getattr(info, "stats_keys", ()), getattr(info, "stats_values", ())):
        if key == name:
            return value
    return None


def main(args=None):
    rclpy.init(args=args)
    node = Inspector()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        if node.state_ != "IDLE" and rclpy.ok():
            node.hover()
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
