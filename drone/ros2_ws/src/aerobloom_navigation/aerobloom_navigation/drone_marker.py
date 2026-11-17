import math

import rclpy
from geometry_msgs.msg import Point, Quaternion
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile
from visualization_msgs.msg import Marker, MarkerArray

# Tello-sized parts in base_link (x forward, z up), m: (type, position, size, yaw, rgba)
WHITE, DARK, PROP, RED = (0.92, 0.92, 0.92, 1.0), (0.2, 0.2, 0.22, 1.0), (0.75, 0.75, 0.8, 0.55), (0.9, 0.15, 0.1, 1.0)
PARTS = [
    (Marker.CUBE, (0.0, 0.0, 0.0), (0.07, 0.05, 0.035), 0.0, WHITE),
    (Marker.CUBE, (0.0, 0.0, 0.0), (0.12, 0.012, 0.01), 45.0, DARK),
    (Marker.CUBE, (0.0, 0.0, 0.0), (0.12, 0.012, 0.01), -45.0, DARK),
    (Marker.CUBE, (0.036, 0.0, 0.0), (0.008, 0.02, 0.016), 0.0, DARK),  # camera
] + [(Marker.CYLINDER, (x, y, 0.016), (0.075, 0.075, 0.004), 0.0, PROP)
     for x in (-0.042, 0.042) for y in (-0.042, 0.042)]


class DroneMarker(Node):
    """Draws the drone in RViz where base_link is, bigger than life so it shows up on a
    garden-sized map: a body, four propellers and a red arrow the way it faces.

        drone/marker   visualization_msgs/MarkerArray, frame-locked to base_link

    `scale` (default 3) multiplies the Tello's real size; set it live with ros2 param set.
    """

    def __init__(self):
        super().__init__("drone_marker")
        self.declare_parameter("frame", "base_link")
        self.declare_parameter("scale", 3.0)
        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.pub_ = self.create_publisher(MarkerArray, "drone/marker", latched)
        # Frame-locked markers follow the frame by themselves; republishing just picks
        # up a new scale and reaches an RViz started later
        self.create_timer(2.0, self.publish)
        self.publish()

    def publish(self):
        frame = self.get_parameter("frame").value
        k = float(self.get_parameter("scale").value)
        markers = []
        for i, (kind, (x, y, z), (sx, sy, sz), yaw, rgba) in enumerate(PARTS):
            m = self.marker(i, kind, frame, rgba)
            m.pose.position = Point(x=x * k, y=y * k, z=z * k)
            m.pose.orientation = Quaternion(z=math.sin(math.radians(yaw) / 2),
                                            w=math.cos(math.radians(yaw) / 2))
            m.scale.x, m.scale.y, m.scale.z = sx * k, sy * k, sz * k
            markers.append(m)
        arrow = self.marker(len(PARTS), Marker.ARROW, frame, RED)
        arrow.points = [Point(x=0.04 * k, z=0.02 * k), Point(x=0.13 * k, z=0.02 * k)]
        arrow.scale.x, arrow.scale.y, arrow.scale.z = 0.012 * k, 0.026 * k, 0.03 * k
        markers.append(arrow)
        self.pub_.publish(MarkerArray(markers=markers))

    def marker(self, i, kind, frame, rgba):
        m = Marker()
        m.header.frame_id = frame
        m.ns, m.id, m.type, m.action = "drone", i, kind, Marker.ADD
        m.frame_locked = True
        m.pose.orientation.w = 1.0
        m.color.r, m.color.g, m.color.b, m.color.a = rgba
        return m


def main(args=None):
    rclpy.init(args=args)
    node = DroneMarker()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
