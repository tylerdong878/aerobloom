import math

import rclpy
from aerobloom_drone.camera_feed_publisher import CameraFeedPublisher
from geometry_msgs.msg import PoseStamped, TransformStamped
from rclpy.executors import MultiThreadedExecutor
from sim import SimTello
from tf2_ros import TransformBroadcaster


class SimDrone(CameraFeedPublisher):
    """camera_feed_publisher flying the simulator: the same camera, tello/state, cmd_vel and
    tello/command, plus where the drone really is.

        map -> base_link   tf, the true pose, standing in for VSLAM (publish_tf)
        sim/pose           geometry_msgs/PoseStamped, the same, always: to compare VSLAM against

    Needs the repo's sim/src on PYTHONPATH; sim.launch.py sets it and the TELLO_SIM_* camera
    settings.
    """

    def __init__(self):
        super().__init__()
        self.declare_parameter("publish_tf", True)
        self.declare_parameter("pose_rate", 30.0)
        self.publish_tf_ = self.get_parameter("publish_tf").value
        self.tf_ = TransformBroadcaster(self)
        self.pose_pub_ = self.create_publisher(PoseStamped, "sim/pose", 10)
        self.create_timer(1.0 / self.get_parameter("pose_rate").value, self.pose_callback)

    def make_tello(self):
        return SimTello()

    def pose_callback(self):
        x, y, z, heading = self.tello_.true_pose()
        # sim heading: 0 = +y, clockwise; ROS yaw: 0 = +x, counter-clockwise
        yaw = math.radians(90.0 - heading)
        stamp = self.get_clock().now().to_msg()
        qz, qw = math.sin(yaw / 2), math.cos(yaw / 2)
        if self.publish_tf_:
            tf = TransformStamped()
            tf.header.stamp, tf.header.frame_id, tf.child_frame_id = stamp, "map", "base_link"
            tf.transform.translation.x, tf.transform.translation.y = x, y
            tf.transform.translation.z = z
            tf.transform.rotation.z, tf.transform.rotation.w = qz, qw
            self.tf_.sendTransform(tf)
        pose = PoseStamped()
        pose.header.stamp, pose.header.frame_id = stamp, "map"
        pose.pose.position.x, pose.pose.position.y, pose.pose.position.z = x, y, z
        pose.pose.orientation.z, pose.pose.orientation.w = qz, qw
        self.pose_pub_.publish(pose)


def main(args=None):
    rclpy.init(args=args)
    node = SimDrone()
    executor = MultiThreadedExecutor()
    executor.add_node(node)
    try:
        executor.spin()
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
