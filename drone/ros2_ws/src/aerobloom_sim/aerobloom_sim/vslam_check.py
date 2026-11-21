import math

import rclpy
from geometry_msgs.msg import PoseStamped
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.time import Time
from std_msgs.msg import Float32
from tf2_ros import Buffer, TransformListener


def yaw_of(q):
    return math.atan2(2.0 * (q.w * q.z + q.x * q.y), 1.0 - 2.0 * (q.y * q.y + q.z * q.z))


def wrap(angle):
    return (angle + math.pi) % (2 * math.pi) - math.pi


class VslamCheck(Node):
    """How far VSLAM's pose is from where the sim drone really is.

    RTAB-Map's map starts wherever mapping began, so the first pose pair fixes the offset
    and rotation between its map and the sim's; after that, every pose is compared:

        sim/vslam_error/position   std_msgs/Float32, horizontal error, m
        sim/vslam_error/height     std_msgs/Float32, m (VSLAM above truth is positive)
        sim/vslam_error/yaw        std_msgs/Float32, deg

    and a summary is logged every `log_every` seconds. Plot with rqt_plot.
    """

    def __init__(self):
        super().__init__("vslam_check")
        self.declare_parameter("map_frame", "map")
        self.declare_parameter("base_frame", "base_link")
        self.declare_parameter("log_every", 5.0)
        self.map_ = self.get_parameter("map_frame").value
        self.base_ = self.get_parameter("base_frame").value
        self.tf_ = Buffer()
        self.listener_ = TransformListener(self.tf_, self)
        self.truth_ = None
        self.align_ = None  # (dx, dy, dz, dyaw): sim pose -> VSLAM map
        self.worst_ = 0.0
        self.pubs_ = {name: self.create_publisher(Float32, f"sim/vslam_error/{name}", 10)
                      for name in ("position", "height", "yaw")}
        self.create_subscription(PoseStamped, "sim/pose", self.truth_callback, 10)
        self.create_timer(0.1, self.compare)
        self.create_timer(self.get_parameter("log_every").value, self.log)
        self.last_ = None

    def truth_callback(self, msg):
        p = msg.pose.position
        self.truth_ = (p.x, p.y, p.z, yaw_of(msg.pose.orientation))

    def compare(self):
        if self.truth_ is None:
            return
        try:
            tf = self.tf_.lookup_transform(self.map_, self.base_, Time())
        except Exception:
            return
        t = tf.transform.translation
        vslam = (t.x, t.y, t.z, yaw_of(tf.transform.rotation))
        x, y, z, yaw = self.truth_
        if self.align_ is None:
            dyaw = wrap(vslam[3] - yaw)
            c, s = math.cos(dyaw), math.sin(dyaw)
            self.align_ = (vslam[0] - (c * x - s * y), vslam[1] - (s * x + c * y), vslam[2] - z, dyaw)
            self.get_logger().info("Aligned VSLAM's map with the sim at the first pose")
        dx, dy, dz, dyaw = self.align_
        c, s = math.cos(dyaw), math.sin(dyaw)
        expected = (c * x - s * y + dx, s * x + c * y + dy, z + dz, wrap(yaw + dyaw))
        errors = {"position": math.hypot(vslam[0] - expected[0], vslam[1] - expected[1]),
                  "height": vslam[2] - expected[2],
                  "yaw": math.degrees(wrap(vslam[3] - expected[3]))}
        for name, value in errors.items():
            self.pubs_[name].publish(Float32(data=float(value)))
        self.worst_ = max(self.worst_, errors["position"])
        self.last_ = errors

    def log(self):
        if self.last_ is None:
            self.get_logger().info("Waiting for VSLAM (map -> base_link) and sim/pose")
            return
        e = self.last_
        self.get_logger().info(
            f"VSLAM error: {e['position']:.2f} m across, {e['height']:+.2f} m height, "
            f"{e['yaw']:+.1f} deg yaw (worst across so far {self.worst_:.2f} m)")


def main(args=None):
    rclpy.init(args=args)
    node = VslamCheck()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
