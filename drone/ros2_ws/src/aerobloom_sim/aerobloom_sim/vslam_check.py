import math
from pathlib import Path

import rclpy
import yaml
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

    RTAB-Map's map starts wherever mapping began. Given the map's tag_poses.yaml
    (map_tags_file) and the sim's (world_tags_file), the tags both have fix the offset and
    rotation between the two; otherwise the first pose pair does. Then every pose is
    compared:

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
        self.declare_parameter("map_tags_file", "")
        self.declare_parameter("world_tags_file", "")
        self.map_ = self.get_parameter("map_frame").value
        self.base_ = self.get_parameter("base_frame").value
        self.tf_ = Buffer()
        self.listener_ = TransformListener(self.tf_, self)
        self.truth_ = None
        self.align_ = self.align_on_tags()  # (dx, dy, dz, dyaw): sim pose -> VSLAM map
        self.worst_ = 0.0
        self.pubs_ = {name: self.create_publisher(Float32, f"sim/vslam_error/{name}", 10)
                      for name in ("position", "height", "yaw")}
        self.create_subscription(PoseStamped, "sim/pose", self.truth_callback, 10)
        self.create_timer(0.1, self.compare)
        self.create_timer(self.get_parameter("log_every").value, self.log)
        self.last_ = None

    def align_on_tags(self):
        files = [self.get_parameter(n).value for n in ("map_tags_file", "world_tags_file")]
        if not all(files) or not all(Path(f).exists() for f in files):
            return None
        vslam, world = ({tid: t["position"] for tid, t in
                         ((yaml.safe_load(Path(f).read_text()) or {}).get("tags") or {}).items()}
                        for f in files)
        common = sorted(set(vslam) & set(world))
        if len(common) < 2:
            self.get_logger().warn(f"Only {len(common)} tag(s) in both maps; aligning on the first pose")
            return None
        # 2D rigid fit (Kabsch) of the sim's tag positions onto the map's
        a = [world[t] for t in common]
        b = [vslam[t] for t in common]
        ca = [sum(p[i] for p in a) / len(a) for i in range(3)]
        cb = [sum(p[i] for p in b) / len(b) for i in range(3)]
        sxx = sum((p[0] - ca[0]) * (q[0] - cb[0]) + (p[1] - ca[1]) * (q[1] - cb[1]) for p, q in zip(a, b))
        sxy = sum((p[0] - ca[0]) * (q[1] - cb[1]) - (p[1] - ca[1]) * (q[0] - cb[0]) for p, q in zip(a, b))
        dyaw = math.atan2(sxy, sxx)
        c, s = math.cos(dyaw), math.sin(dyaw)
        align = (cb[0] - (c * ca[0] - s * ca[1]), cb[1] - (s * ca[0] + c * ca[1]), cb[2] - ca[2], dyaw)
        worst = max(math.hypot(c * p[0] - s * p[1] + align[0] - q[0], s * p[0] + c * p[1] + align[1] - q[1])
                    for p, q in zip(a, b))
        self.get_logger().info(f"Aligned VSLAM's map with the sim on tags {common} "
                               f"(worst tag {worst:.2f} m off)")
        return align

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
