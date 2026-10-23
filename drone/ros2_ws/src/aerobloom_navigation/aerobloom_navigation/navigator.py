import math
import time

import numpy as np
import rclpy
from geometry_msgs.msg import PoseStamped, Twist
from nav_msgs.msg import Path
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from rclpy.time import Time
from sensor_msgs.msg import PointCloud2
from sensor_msgs_py import point_cloud2
from std_msgs.msg import Bool, Empty
from tf2_ros import Buffer, TransformListener

from .planner import path_clear, plan


DEFAULTS = {
    "map_topic": "/rtabmap/octomap_occupied_space",
    "map_frame": "map",
    "base_frame": "base_link",
    "resolution": 0.1,           # planning voxel size (m)
    "safety_radius": 0.4,        # minimum clearance; generous because mono depth is noisy
    "comfort_radius": 0.8,       # clearance below this costs extra, centring the path
    "min_altitude": 0.4,
    "max_altitude": 2.5,
    "max_speed": 0.3,            # m/s
    "min_speed": 0.08,           # the Tello ignores tiny stick values
    "max_vertical_speed": 0.2,
    "max_yaw_rate": 0.5,         # rad/s
    "speed_per_stick": 1.0,      # m/s at full stick, roughly; the loop corrects the rest
    "yaw_rate_per_stick": 1.5,   # rad/s at full stick
    "lookahead": 0.35,           # shorter cuts corners less, longer is smoother
    "goal_tolerance": 0.2,
    "yaw_tolerance": 0.17,
    "turn_before_move": 0.5,     # rad of heading error above which it turns in place
    "replan_deviation": 0.8,
    "pose_timeout": 1.0,
    "lost_abort": 8.0,
}


class Navigator(Node):
    """Flies the Tello to 3D goals on the VSLAM map.

    Plans on RTAB-Map's OctoMap (see planner.py) and tracks the path by publishing
    cmd_vel, the same topic keyboard_teleop uses, so camera_feed_publisher flies it.
    The Tello only takes velocity sticks, so this is a carrot follower rather than a
    trajectory optimizer: its own controller handles attitude and thrust.

    It turns before it moves so the camera faces the direction of travel. VSLAM
    can only localize on what the camera sees, and flying sideways or backwards
    into unmapped space is how it gets lost.

        in   goal_pose      PoseStamped in map; z <= 0 keeps the current altitude
        in   nav/cancel     Empty
        out  cmd_vel        only while a goal is active
        out  nav/path       planned path, for RViz
        out  nav/active     Bool at 2 Hz; keyboard_teleop stops sending sticks while true
    """

    def __init__(self):
        super().__init__("navigator")

        for name, default in DEFAULTS.items():
            self.declare_parameter(name, default)
        self.cfg_ = {name: self.get_parameter(name).value for name in DEFAULTS}

        self.tf_buffer_ = Buffer()
        self.tf_listener_ = TransformListener(self.tf_buffer_, self)

        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL,
                             reliability=ReliabilityPolicy.RELIABLE)
        self.create_subscription(PointCloud2, self.cfg_["map_topic"], self.map_callback, latched)
        self.create_subscription(PoseStamped, "goal_pose", self.goal_callback, 10)
        self.create_subscription(Empty, "nav/cancel", lambda _: self.stop("cancelled"), 10)
        self.cmd_pub_ = self.create_publisher(Twist, "cmd_vel", 10)
        self.path_pub_ = self.create_publisher(Path, "nav/path", latched)
        self.active_pub_ = self.create_publisher(Bool, "nav/active", 10)

        self.obstacles_ = np.empty((0, 3))
        self.goal_ = None          # (position, yaw)
        self.path_ = None
        self.progress_ = 0
        self.lost_since_ = None
        self.last_v_, self.last_yaw_rate_ = np.zeros(3), 0.0

        self.create_timer(0.1, self.control_step)
        self.create_timer(0.5, lambda: self.active_pub_.publish(Bool(data=self.goal_ is not None)))
        self.get_logger().info("Waiting for a map and a goal (RViz 2D Goal Pose, or goal_pose)")

    # Inputs

    def map_callback(self, msg):
        self.obstacles_ = point_cloud2.read_points_numpy(msg, field_names=("x", "y", "z"))
        if self.path_ is not None and not path_clear(
                self.obstacles_, self.path_[self.progress_:], self.cfg_["resolution"],
                self.cfg_["safety_radius"], self.cfg_["min_altitude"], self.cfg_["max_altitude"]):
            self.get_logger().info("Map update blocks the path, replanning")
            self.replan()

    def goal_callback(self, msg):
        if msg.header.frame_id and msg.header.frame_id != self.cfg_["map_frame"]:
            self.get_logger().error(
                f"Goal must be in {self.cfg_['map_frame']}, got {msg.header.frame_id}")
            return
        pose = self.pose()
        if pose is None:
            self.get_logger().error("No pose yet (is VSLAM tracking?), ignoring goal")
            return
        g = msg.pose.position
        z = g.z if g.z > 0.0 else pose[0][2]
        z = min(max(z, self.cfg_["min_altitude"]), self.cfg_["max_altitude"])
        self.goal_ = (np.array([g.x, g.y, z]), yaw_of(msg.pose.orientation))
        self.get_logger().info(f"Goal ({g.x:.2f}, {g.y:.2f}, {z:.2f})")
        self.replan()

    # Planning

    def replan(self):
        pose = self.pose()
        if pose is None or self.goal_ is None:
            return
        if not len(self.obstacles_):
            self.get_logger().warn("Planning with an empty map")
        c = self.cfg_
        t = time.monotonic()
        path, info = plan(self.obstacles_, pose[0], self.goal_[0], resolution=c["resolution"],
                          safety=c["safety_radius"], comfort=c["comfort_radius"],
                          z_min=c["min_altitude"], z_max=c["max_altitude"])
        if path is None:
            self.stop(f"no plan: {info}")
            return
        self.path_, self.progress_ = path, 0
        length = float(np.sum(np.linalg.norm(np.diff(path, axis=0), axis=1)))
        self.get_logger().info(
            f"Planned {length:.1f} m in {time.monotonic() - t:.2f} s")
        self.publish_path()

    def publish_path(self):
        msg = Path()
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

    def stop(self, reason):
        if self.goal_ is not None:
            self.get_logger().info(f"Stopping: {reason}")
            self.cmd_pub_.publish(Twist())
            self.active_pub_.publish(Bool(data=False))
        self.goal_, self.path_ = None, None
        self.last_v_, self.last_yaw_rate_ = np.zeros(3), 0.0
        self.publish_path()

    # Tracking

    def pose(self):
        """(position, yaw, age in s) of base_link in map, or None if missing or stale."""
        try:
            tf = self.tf_buffer_.lookup_transform(
                self.cfg_["map_frame"], self.cfg_["base_frame"], Time())
        except Exception:
            return None
        age = (self.get_clock().now() - Time.from_msg(tf.header.stamp)).nanoseconds * 1e-9
        if age > self.cfg_["pose_timeout"]:
            return None
        t = tf.transform.translation
        return np.array([t.x, t.y, t.z]), yaw_of(tf.transform.rotation), age

    def control_step(self):
        if self.goal_ is None or self.path_ is None:
            return
        c = self.cfg_
        pose = self.pose()
        if pose is None:
            # Hover and wait for VSLAM to relocalize; give up if it doesn't
            self.cmd_pub_.publish(Twist())
            self.last_v_, self.last_yaw_rate_ = np.zeros(3), 0.0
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

        # Progress only moves forward, so a path that loops near itself isn't skipped
        window = self.path_[self.progress_:self.progress_ + 30]
        d = np.linalg.norm(window - pos, axis=1)
        self.progress_ += int(np.argmin(d))
        if d.min() > c["replan_deviation"]:
            self.get_logger().info("Off the path, replanning")
            self.replan()
            return

        goal, goal_yaw = self.goal_
        to_goal = goal - pos
        at_goal = np.linalg.norm(to_goal) < c["goal_tolerance"]
        if at_goal and abs(wrap(goal_yaw - yaw)) < c["yaw_tolerance"]:
            self.stop("goal reached")
            return

        seg = np.linalg.norm(np.diff(self.path_[self.progress_:], axis=0), axis=1)
        k = self.progress_ + int(np.searchsorted(np.cumsum(seg), c["lookahead"]))
        carrot = self.path_[min(k, len(self.path_) - 1)]
        to_carrot = carrot - pos
        horizontal = math.hypot(to_carrot[0], to_carrot[1])

        if at_goal:
            yaw_target = goal_yaw
        elif horizontal > 0.15:
            yaw_target = math.atan2(to_carrot[1], to_carrot[0])
        else:
            yaw_target = yaw
        yaw_err = wrap(yaw_target - yaw)

        # Slow down over the last metre
        speed = max(c["min_speed"], c["max_speed"] * min(1.0, float(np.linalg.norm(to_goal))))
        v = np.zeros(3)
        if not at_goal:
            direction = to_carrot / max(np.linalg.norm(to_carrot), 1e-6)
            v = direction * speed
            v[2] = np.clip(to_carrot[2], -c["max_vertical_speed"], c["max_vertical_speed"])
            if abs(yaw_err) > c["turn_before_move"]:
                v[:2] = 0.0

        yaw_rate = float(np.clip(1.5 * yaw_err, -c["max_yaw_rate"], c["max_yaw_rate"]))
        self.last_v_, self.last_yaw_rate_ = v, yaw_rate

        cmd = Twist()
        cmd.linear.x = (math.cos(yaw) * v[0] + math.sin(yaw) * v[1]) / c["speed_per_stick"]
        cmd.linear.y = (-math.sin(yaw) * v[0] + math.cos(yaw) * v[1]) / c["speed_per_stick"]
        cmd.linear.z = v[2] / c["speed_per_stick"]
        cmd.angular.z = yaw_rate / c["yaw_rate_per_stick"]
        self.cmd_pub_.publish(cmd)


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
