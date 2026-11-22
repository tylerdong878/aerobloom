import json
import math
import time
from pathlib import Path

import rclpy
import yaml
from aerobloom_drone.camera_feed_publisher import CameraFeedPublisher
from geometry_msgs.msg import PoseStamped, TransformStamped
from rclpy.executors import ExternalShutdownException, MultiThreadedExecutor
from rclpy.qos import DurabilityPolicy, QoSProfile
from sim import SimTello
from std_msgs.msg import String
from tf2_ros import StaticTransformBroadcaster, TransformBroadcaster


class SimDrone(CameraFeedPublisher):
    """camera_feed_publisher flying the simulator: the same camera, tello/state, cmd_vel and
    tello/command, plus where the drone really is.

        map -> base_link   tf, the true pose, standing in for VSLAM (publish_tf; tf_parent
                           odom: as odometry, for mapping with true poses)
        map -> tag_<id>    static tf for each tag in tag_poses_file, all in one message:
                           separate static publishers can take seconds to be discovered
        sim/pose           geometry_msgs/PoseStamped, the same, always: to compare VSLAM against

The camera draws the garden's season, time of day and weather from garden/state (the
garden node); without it, a summer day.

    Needs the repo's sim/src on PYTHONPATH; sim.launch.py sets it and the TELLO_SIM_* camera
    settings.
    """

    def __init__(self):
        super().__init__()
        self.declare_parameter("publish_tf", True)
        self.declare_parameter("tf_parent", "map")
        self.declare_parameter("pose_rate", 30.0)
        self.declare_parameter("tag_poses_file", "")
        self.publish_tf_ = self.get_parameter("publish_tf").value
        self.tf_parent_ = self.get_parameter("tf_parent").value
        self.tf_ = TransformBroadcaster(self)
        self.pose_pub_ = self.create_publisher(PoseStamped, "sim/pose", 10)
        self.create_timer(1.0 / self.get_parameter("pose_rate").value, self.pose_callback)
        self.static_tf_ = StaticTransformBroadcaster(self)
        self.publish_tags(self.get_parameter("tag_poses_file").value)
        self.create_subscription(String, "garden/state", self.garden_callback,
                                 QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL))

    def garden_callback(self, msg):
        self.tello_.env = {**json.loads(msg.data), "received": time.time()}

    def publish_tags(self, path):
        if not path:
            return
        tags = (yaml.safe_load(Path(path).read_text()) or {}).get("tags") or {}
        frames = []
        for tid, pose in tags.items():
            tf = TransformStamped()
            tf.header.stamp = self.get_clock().now().to_msg()
            tf.header.frame_id, tf.child_frame_id = "map", f"tag_{tid}"
            t, r = tf.transform.translation, tf.transform.rotation
            t.x, t.y, t.z = (float(v) for v in pose["position"])
            r.x, r.y, r.z, r.w = (float(v) for v in pose["orientation"])
            frames.append(tf)
        self.static_tf_.sendTransform(frames)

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
            tf.header.stamp, tf.header.frame_id, tf.child_frame_id = stamp, self.tf_parent_, "base_link"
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
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
