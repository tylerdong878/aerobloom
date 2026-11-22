import time

import numpy as np
from aerobloom_interfaces.msg import TelloState
from rclpy.time import Time
from tf2_ros import Buffer, TransformListener


class DronePose:
    """Where the drone is, for the navigator and the inspector.

    x, y and yaw come from VSLAM (map -> base_link). Height comes from the Tello's own
    sensor while it flies (height_source: tello): monocular depth gets heights badly
    wrong, while the Tello's h (cm above its takeoff point, from its downward ToF and
    barometer) stays within a few cm. takeoff_height is how far above the floor it took
    off from (0: the floor); the floor itself is estimated from the map.

    Reads map_frame, base_frame, pose_timeout, height_source and takeoff_height from the
    owner's config dict on every call, so `ros2 param set` takes effect straight away.
    """

    def __init__(self, node, cfg):
        self.node_, self.cfg_ = node, cfg
        self.tf_ = Buffer()
        self.listener_ = TransformListener(self.tf_, node)
        self.floor = None
        self.tello_ = None
        node.create_subscription(TelloState, "tello/state", self.on_state, 10)

    def on_state(self, msg):
        self.tello_ = (msg, time.monotonic())

    def height(self):
        """Map z from the Tello's height, or None to fall back on VSLAM."""
        if self.cfg_["height_source"] != "tello" or self.floor is None or self.tello_ is None:
            return None
        msg, received = self.tello_
        # On the ground (ToF reads 10, or 6553 for no reading) h is meaningless, and old
        # state is worse than VSLAM
        if time.monotonic() - received > 0.5 or msg.tof <= 10 or msg.tof >= 6553:
            return None
        return self.floor + self.cfg_["takeoff_height"] + msg.h / 100.0

    def get(self):
        """(position, yaw, age in s) of base_link in map, or None if missing or stale."""
        try:
            tf = self.tf_.lookup_transform(self.cfg_["map_frame"], self.cfg_["base_frame"], Time())
        except Exception:
            return None
        age = (self.node_.get_clock().now() - Time.from_msg(tf.header.stamp)).nanoseconds * 1e-9
        if age > self.cfg_["pose_timeout"]:
            return None
        t, q = tf.transform.translation, tf.transform.rotation
        z = self.height()
        pos = np.array([t.x, t.y, t.z if z is None else z])
        return pos, float(np.arctan2(2.0 * (q.w * q.z + q.x * q.y),
                                     1.0 - 2.0 * (q.y * q.y + q.z * q.z))), age
