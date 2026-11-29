import math
import time
from pathlib import Path

import numpy as np
import rclpy
import yaml
from aerobloom_interfaces.msg import TagDetections
from geometry_msgs.msg import PoseWithCovarianceStamped, TransformStamped
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from sensor_msgs.msg import PointCloud2
from sensor_msgs_py import point_cloud2
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.time import Time
from tf2_ros import Buffer, TransformBroadcaster, TransformListener


class Localizer(Node):
    """Where the drone is on the map, from every source that can say so. Owns map -> odom
    (RTAB-Map runs with publish_tf_map false) and moves it on each fix:

        rtabmap/localization_pose   RTAB-Map matched the camera to the map
        tags/detections             a tag on the map, seen within tag_max_range
        initialpose                 RViz's 2D Pose Estimate: "it's here", always taken
        start_waypoint              assume it starts there (the dock), e.g. home, until
                                    the first fix within start_trust_m says otherwise

    Between fixes the drone moves with odometry (odom -> base_link). A fix that disagrees
    with where odometry says the drone is by more than gate_m (plus drift_per_m of the
    distance flown since the last fix) is held back until a fix from another source agrees with it (or the same
    source again, after stuck_s with nothing accepted), so one bad tag pose or a wrong
    RTAB-Map match can't throw the drone across the map. Height stays odometry's.

        localization/fix   geometry_msgs/PoseWithCovarianceStamped, each accepted fix
    """

    def __init__(self):
        super().__init__("localizer")
        for name, default in [("map_frame", "map"), ("odom_frame", "odom"),
                              ("base_frame", "base_link"), ("start_waypoint", ""),
                              ("waypoints_file", ""), ("tag_max_range", 3.0),
                              ("tag_min_px", 30.0), ("tag_alpha", 0.4), ("rtabmap_alpha", 0.8),
                              ("gate_m", 0.5), ("gate_deg", 20.0), ("drift_per_m", 0.15),
                              ("drift_m_per_s", 0.01), ("takeoff_height", 0.0),
                              ("map_topic", "/map_static/octomap_occupied_space"),
                              ("agree_m", 0.3), ("agree_s", 5.0), ("rate", 30.0),
                              ("stuck_s", 10.0), ("ignore_tags", [-1]), ("start_trust_m", 2.0),
                              ("tag_priority_s", 2.0)]:
            self.declare_parameter(name, default)
        self.p = lambda name: self.get_parameter(name).value
        self.map_, self.odom_, self.base_ = (self.p(n) for n in ("map_frame", "odom_frame", "base_frame"))

        self.tf_ = Buffer()
        self.listener_ = TransformListener(self.tf_, self)
        self.broadcaster_ = TransformBroadcaster(self)
        self.est_ = None              # map -> odom as (x, y, z, yaw)
        self.fixed_at_ = None         # monotonic time of the last accepted fix
        self.fixed_odom_ = None       # odometry's x, y then
        self.floor_ = None            # from the map, as the navigator finds it
        self.assumed_ = False         # only start_waypoint so far, no fix seen
        self.tag_fixed_at_ = 0.0      # monotonic time of the last accepted tag fix
        self.pending_ = None          # (source, candidate, time) held back by the gate
        self.warned_at_ = 0.0
        self.unknown_tags_ = set()
        self.start_ = self.start_pose()

        self.fix_pub_ = self.create_publisher(PoseWithCovarianceStamped, "localization/fix", 10)
        self.rtabmap_initial_ = self.create_publisher(PoseWithCovarianceStamped, "rtabmap/initialpose", 1)
        self.create_subscription(PoseWithCovarianceStamped, "rtabmap/localization_pose", self.rtabmap_callback, 10)
        self.create_subscription(PoseWithCovarianceStamped, "initialpose", self.manual_callback, 10)
        self.create_subscription(TagDetections, "tags/detections", self.tags_callback, 10)
        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL,
                             reliability=ReliabilityPolicy.RELIABLE)
        self.create_subscription(PointCloud2, self.p("map_topic"), self.map_callback, latched)
        self.create_timer(1.0 / self.p("rate"), self.publish)

    def map_callback(self, msg):
        z = point_cloud2.read_points_numpy(msg, field_names=("z",))
        if len(z):
            self.floor_ = float(np.percentile(z, 2))

    def start_pose(self):
        name = self.p("start_waypoint")
        if not name:
            return None
        path = Path(self.p("waypoints_file"))
        wp = ((yaml.safe_load(path.read_text()) or {}).get("waypoints") or {}).get(name) if path.exists() else None
        if wp is None:
            self.get_logger().error(f"No waypoint '{name}' in {path}; not assuming a start")
            return None
        return wp["x"], wp["y"], wp["yaw"]

    def odom_base(self, stamp=None):
        tf = lookup(self.tf_, self.odom_, self.base_, stamp)
        return None if tf is None else from_transform(tf.transform)

    def publish(self):
        if self.est_ is None and self.start_ is not None:
            odom = self.odom_base()
            if odom is not None:
                x, y, yaw = self.start_
                self.fix(f"start at {self.p('start_waypoint')}", None, planar_matrix(x, y, odom[2, 3], yaw),
                         always=True, odom=odom)
                self.assumed_ = True
        x, y, z, yaw = self.est_ or (0.0, 0.0, 0.0, 0.0)
        if self.floor_ is not None:
            # Odometry's height is the Tello's, above where it took off: put that on the floor
            z = self.floor_ + self.p("takeoff_height")
        tf = TransformStamped()
        tf.header.stamp = self.get_clock().now().to_msg()
        tf.header.frame_id, tf.child_frame_id = self.map_, self.odom_
        tf.transform.translation.x, tf.transform.translation.y, tf.transform.translation.z = x, y, z
        tf.transform.rotation.z, tf.transform.rotation.w = math.sin(yaw / 2), math.cos(yaw / 2)
        self.broadcaster_.sendTransform(tf)

    def rtabmap_callback(self, msg):
        # Close to a tag its fixes are far more precise than RTAB-Map's, which would nudge
        # the drone 20-30 cm while it lines up and films
        if time.monotonic() - self.tag_fixed_at_ < self.p("tag_priority_s"):
            return
        self.fix("RTAB-Map", Time.from_msg(msg.header.stamp), from_pose(msg.pose.pose))

    def manual_callback(self, msg):
        odom = self.odom_base()
        if odom is None:
            self.get_logger().warn("2D Pose Estimate ignored: no odometry yet")
            return
        p, q = msg.pose.pose.position, msg.pose.pose.orientation
        yaw = math.atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z))
        # RViz gives a spot on the ground; keep the height odometry has
        z = odom[2, 3]
        self.fix("2D Pose Estimate", None, planar_matrix(p.x, p.y, z, yaw), always=True, odom=odom)
        self.rtabmap_initial_.publish(msg)

    def tags_callback(self, msg):
        if not msg.tags:
            return
        stamp = Time.from_msg(msg.header.stamp)
        try:
            base_cam = from_transform(self.tf_.lookup_transform(self.base_, msg.header.frame_id, Time()).transform)
        except Exception:
            return
        for tag in msg.tags:
            p = tag.pose.position
            if (tag.id in self.unknown_tags_ or tag.id in self.p("ignore_tags")
                    or tag.size_px < self.p("tag_min_px")
                    or math.dist((p.x, p.y, p.z), (0, 0, 0)) > self.p("tag_max_range")):
                continue
            try:
                map_tag = from_transform(self.tf_.lookup_transform(self.map_, f"tag_{tag.id}", Time()).transform)
            except Exception:
                self.unknown_tags_.add(tag.id)
                continue
            map_base = map_tag @ np.linalg.inv(from_pose(tag.pose)) @ np.linalg.inv(base_cam)
            # A tag pose that flipped (planar ambiguity) puts the drone at a steep tilt
            if math.degrees(math.acos(np.clip(map_base[2, 2], -1, 1))) > 25:
                continue
            self.fix(f"tag {tag.id}", stamp, map_base)

    def current(self, odom):
        return planar_matrix(*self.est_) @ odom

    def fix(self, source, stamp, map_base, always=False, odom=None):
        odom = odom if odom is not None else self.odom_base(stamp)
        if odom is None:
            return
        candidate = planar(map_base @ np.linalg.inv(odom))
        now = time.monotonic()
        if self.est_ is None or always:
            return self.accept(source, candidate, 1.0, odom, stamp)
        here = self.current(odom)
        off = math.hypot(map_base[0, 3] - here[0, 3], map_base[1, 3] - here[1, 3])
        turn = abs(math.degrees(wrap(yaw_of(map_base) - yaw_of(here))))
        # Odometry drifts as the drone flies, not while it sits on the dock
        flown = math.dist(odom[:2, 3], self.fixed_odom_)
        allowed = (self.p("gate_m") + self.p("drift_per_m") * flown
                   + self.p("drift_m_per_s") * min(now - self.fixed_at_, 60.0))
        alpha = self.p("rtabmap_alpha") if source == "RTAB-Map" else self.p("tag_alpha")
        if off <= allowed and turn <= self.p("gate_deg"):
            return self.accept(source, candidate, alpha, odom, stamp)
        if self.assumed_ and off <= self.p("start_trust_m") and turn <= 45:
            # The start was only assumed: the first real fix nearby replaces it
            self.get_logger().warn(f"{source} puts the drone {off:.1f} m / {turn:.0f} deg from "
                                   f"{self.p('start_waypoint')}: moving it (save that waypoint again?)")
            return self.accept(source, candidate, 1.0, odom, stamp)
        pending = self.pending_
        # Normally a second opinion has to come from another source; after stuck_s with
        # nothing accepted, odometry is likely what's wrong, so the same source will do
        stuck = now - self.fixed_at_ > self.p("stuck_s")
        if (pending is not None and (pending[0] != source or stuck)
                and now - pending[2] < self.p("agree_s")
                and math.dist(pending[1][:2], candidate[:2]) < self.p("agree_m")
                and abs(wrap(pending[1][3] - candidate[3])) < math.radians(self.p("gate_deg") / 2)):
            self.get_logger().warn(f"{source} and {pending[0]} agree the drone is {off:.1f} m from "
                                   "where odometry had it: moving it")
            return self.accept(source, candidate, 1.0, odom, stamp)
        self.pending_ = (source, candidate, now)
        if now - self.warned_at_ > 2.0:
            self.warned_at_ = now
            self.get_logger().warn(f"Ignoring {source}: it puts the drone {off:.1f} m / {turn:.0f} deg "
                                   "from where odometry has it, until another source agrees")

    def accept(self, source, candidate, alpha, odom, stamp):
        first = self.est_ is None
        if first:
            self.est_, moved = candidate, 0.0
        else:
            before = self.current(odom)[:2, 3]
            x, y, z, yaw = self.est_
            cx, cy, cz, cyaw = candidate
            # Height stays: odometry's comes from the Tello's height sensor, better than any fix
            self.est_ = (x + alpha * (cx - x), y + alpha * (cy - y), z,
                         wrap(yaw + alpha * wrap(cyaw - yaw)))
            moved = math.dist(before, self.current(odom)[:2, 3])
        if first or alpha == 1.0 or moved > 0.2:
            self.get_logger().info(f"Localized by {source}" + ("" if first else f" (moved {moved:.2f} m)"))
        self.fixed_at_ = time.monotonic()
        if source.startswith("tag "):
            self.tag_fixed_at_ = self.fixed_at_
        self.fixed_odom_ = odom[:2, 3].copy()
        self.pending_ = None
        self.assumed_ = False
        pose = self.current(odom)
        msg = PoseWithCovarianceStamped()
        msg.header.stamp = (stamp or self.get_clock().now()).to_msg()
        msg.header.frame_id = self.map_
        msg.pose.pose.position.x, msg.pose.pose.position.y, msg.pose.pose.position.z = pose[:3, 3]
        yaw = yaw_of(pose)
        msg.pose.pose.orientation.z, msg.pose.pose.orientation.w = math.sin(yaw / 2), math.cos(yaw / 2)
        self.fix_pub_.publish(msg)


def lookup(buffer, parent, child, stamp=None, slack=0.3):
    """The transform at stamp, or the latest one if stamp is a little newer than it (a
    camera frame arriving before the odometry update after it); None if neither."""
    try:
        return buffer.lookup_transform(parent, child, stamp or Time())
    except Exception:
        if stamp is None:
            return None
    try:
        tf = buffer.lookup_transform(parent, child, Time())
    except Exception:
        return None
    return tf if abs((stamp - Time.from_msg(tf.header.stamp)).nanoseconds) * 1e-9 < slack else None


def wrap(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


def yaw_of(m):
    return math.atan2(m[1, 0], m[0, 0])


def planar(m):
    """(x, y, z, yaw) of a transform, dropping roll and pitch (map and odom are both level)."""
    return float(m[0, 3]), float(m[1, 3]), float(m[2, 3]), yaw_of(m)


def planar_matrix(x, y, z, yaw):
    c, s = math.cos(yaw), math.sin(yaw)
    return np.array([[c, -s, 0, x], [s, c, 0, y], [0, 0, 1, z], [0, 0, 0, 1.0]])


def matrix(t, q):
    x, y, z, w = q
    m = np.eye(4)
    m[:3, :3] = [[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                 [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                 [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]
    m[:3, 3] = t
    return m


def from_transform(t):
    return matrix((t.translation.x, t.translation.y, t.translation.z),
                  (t.rotation.x, t.rotation.y, t.rotation.z, t.rotation.w))


def from_pose(p):
    return matrix((p.position.x, p.position.y, p.position.z),
                  (p.orientation.x, p.orientation.y, p.orientation.z, p.orientation.w))


def main(args=None):
    rclpy.init(args=args)
    node = Localizer()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
