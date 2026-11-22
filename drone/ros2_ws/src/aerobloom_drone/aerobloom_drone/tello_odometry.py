import math

import rclpy
from aerobloom_interfaces.msg import TelloState
from geometry_msgs.msg import TransformStamped
from nav_msgs.msg import Odometry
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.time import Time
from tf2_ros import TransformBroadcaster


class TelloOdometry(Node):
    """Dead reckoning from tello/state, published as nav_msgs/Odometry on tello/odom.

    Measured on our Tello (flights tello_flight3/4): vgx/vgy/vgz are dm/s in the frame
    the yaw reading is measured in (x along yaw 0, y along yaw +90, z down), not the
    body frame, and that frame does not reset at takeoff. yaw is degrees, clockwise
    positive. h is cm above takeoff. This converts to ROS axes (x, y left, z up, yaw
    counter-clockwise), so odometry is continuous across takeoffs.

    Speeds come in 0.1 m/s steps, so slow drift reads as zero and position drifts by
    metres per minute: use it as an odometry guess between camera fixes, not alone.
    """

    def __init__(self):
        super().__init__("tello_odometry")
        self.declare_parameter("odom_frame", "tello_odom")
        self.declare_parameter("base_frame", "base_link")
        # rgbd_odometry already owns odom -> base_link when VSLAM runs; avoid two parents
        self.declare_parameter("publish_tf", False)
        # The Tello rounds its speeds down to whole dm/s (0.28 m/s reads 2): add back half a
        # step on each non-zero reading. Without it, flights came up ~1 m short on 3.5 m
        self.declare_parameter("speed_offset_dms", 0.5)
        self.odom_frame_ = self.get_parameter("odom_frame").value
        self.base_frame_ = self.get_parameter("base_frame").value
        self.publish_tf_ = self.get_parameter("publish_tf").value

        self.x_ = self.y_ = 0.0
        self.last_ = None

        self.pub_ = self.create_publisher(Odometry, "tello/odom", 10)
        self.tf_ = TransformBroadcaster(self) if self.publish_tf_ else None
        self.create_subscription(TelloState, "tello/state", self.on_state, 10)

    def on_state(self, s):
        t = Time.from_msg(s.header.stamp).nanoseconds * 1e-9
        dt = 0.0 if self.last_ is None else min(max(t - self.last_, 0.0), 0.5)
        self.last_ = t

        # Tello (x, y right, z down, yaw clockwise) -> ROS (x, y left, z up, yaw ccw)
        k = self.get_parameter("speed_offset_dms").value
        def speed(v):
            return 0.0 if v == 0 else (v + math.copysign(k, v)) / 10.0
        wx, wy, vz = speed(s.vgx), -speed(s.vgy), -speed(s.vgz)
        if s.tof <= 10 or s.tof >= 6553:
            # On the ground (ToF bottoms out at 10 cm); ignore handling after landing
            wx = wy = vz = 0.0
        self.x_ += wx * dt
        self.y_ += wy * dt
        z = s.h / 100.0
        yaw = -math.radians(s.yaw)

        msg = Odometry()
        msg.header.stamp = s.header.stamp
        msg.header.frame_id = self.odom_frame_
        msg.child_frame_id = self.base_frame_
        p = msg.pose.pose
        p.position.x, p.position.y, p.position.z = self.x_, self.y_, z
        p.orientation.z, p.orientation.w = math.sin(yaw / 2), math.cos(yaw / 2)
        # Twist is in the body frame
        cy, sy = math.cos(yaw), math.sin(yaw)
        msg.twist.twist.linear.x = cy * wx + sy * wy
        msg.twist.twist.linear.y = -sy * wx + cy * wy
        msg.twist.twist.linear.z = vz
        # 0.1 m/s quantization, 10 cm height steps; position uncertainty grows, so leave
        # pose covariance to the consumer and report the measurement noise on the twist
        msg.pose.covariance[0] = msg.pose.covariance[7] = 0.25
        msg.pose.covariance[14] = 0.01
        msg.pose.covariance[35] = 0.01
        msg.twist.covariance[0] = msg.twist.covariance[7] = msg.twist.covariance[14] = 0.0025
        self.pub_.publish(msg)

        if self.tf_ is not None:
            tf = TransformStamped()
            tf.header = msg.header
            tf.child_frame_id = self.base_frame_
            tf.transform.translation.x, tf.transform.translation.y = self.x_, self.y_
            tf.transform.translation.z = z
            tf.transform.rotation = p.orientation
            self.tf_.sendTransform(tf)


def main(args=None):
    rclpy.init(args=args)
    node = TelloOdometry()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
