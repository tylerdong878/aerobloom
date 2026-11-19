import math
import time

import cv2
import numpy as np
import rclpy
import yaml
from aerobloom_interfaces.msg import TagDetection, TagDetections
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy
from sensor_msgs.msg import CompressedImage


class TagDetector(Node):
    """Finds AprilTags in the Tello's camera feed and estimates where each one is.

    RTAB-Map uses tags for localization internally but publishes nothing per frame, so
    this is what the inspector uses to check it is looking at the right plant and to
    line up on it. Every processed frame gives one message, empty when no tag is seen:

        tags/detections    aerobloom_interfaces/TagDetections, poses in the camera frame
    """

    def __init__(self):
        super().__init__("tag_detector")
        self.declare_parameter("camera_info_file", "")
        self.declare_parameter("tag_size", 0.15)       # black square's side, m
        self.declare_parameter("dictionary", "DICT_APRILTAG_36h11")
        self.declare_parameter("max_rate", 15.0)       # frames/s; the feed is ~30

        self.tag_size_ = self.get_parameter("tag_size").value
        self.period_ = 1.0 / self.get_parameter("max_rate").value
        self.load_calibration(self.get_parameter("camera_info_file").value)
        aruco = cv2.aruco
        self.dictionary_ = aruco.getPredefinedDictionary(
            getattr(aruco, self.get_parameter("dictionary").value))
        self.params_ = aruco.DetectorParameters_create()
        self.params_.cornerRefinementMethod = aruco.CORNER_REFINE_SUBPIX

        self.pub_ = self.create_publisher(TagDetections, "tags/detections", 10)
        latest_only = QoSProfile(depth=1, reliability=ReliabilityPolicy.BEST_EFFORT)
        self.create_subscription(
            CompressedImage, "camera/image_raw/compressed", self.image_callback, latest_only)
        self.last_ = 0.0
        self.seen_ = set()

    def load_calibration(self, path):
        if not path:
            raise ValueError("camera_info_file is required")
        with open(path) as f:
            calib = yaml.safe_load(f)
        self.calib_size_ = (calib["image_width"], calib["image_height"])
        self.K_ = np.array(calib["camera_matrix"]["data"], np.float64).reshape(3, 3)
        self.D_ = np.array(calib["distortion_coefficients"]["data"], np.float64)

    def image_callback(self, msg):
        now = time.monotonic()
        if now - self.last_ < self.period_:
            return
        self.last_ = now
        gray = cv2.imdecode(np.frombuffer(msg.data, np.uint8), cv2.IMREAD_GRAYSCALE)
        if gray is None:
            return
        h, w = gray.shape
        K = self.K_.copy()
        K[:2] *= np.array([[w / self.calib_size_[0]], [h / self.calib_size_[1]]])

        out = TagDetections(header=msg.header)
        corners, ids, _ = cv2.aruco.detectMarkers(gray, self.dictionary_, parameters=self.params_)
        if ids is not None:
            rvecs, tvecs, _ = cv2.aruco.estimatePoseSingleMarkers(
                corners, self.tag_size_, K, self.D_)
            for c, tid, rvec, tvec in zip(corners, ids.flatten(), rvecs, tvecs):
                c = c.reshape(4, 2)
                det = TagDetection(id=int(tid))
                det.pose.position.x, det.pose.position.y, det.pose.position.z = \
                    (float(v) for v in tvec.flatten())
                q = det.pose.orientation
                q.x, q.y, q.z, q.w = quaternion(cv2.Rodrigues(rvec.flatten())[0])
                centre = c.mean(axis=0)
                det.center_x = float(2.0 * centre[0] / w - 1.0)
                det.center_y = float(2.0 * centre[1] / h - 1.0)
                det.size_px = float(np.mean(np.linalg.norm(c - np.roll(c, 1, axis=0), axis=1)))
                out.tags.append(det)
                if det.id not in self.seen_:
                    self.seen_.add(det.id)
                    self.get_logger().info(f"Tag {det.id} at {float(tvec.flatten()[2]):.2f} m")
        self.pub_.publish(out)


def quaternion(R):
    """(x, y, z, w) of a rotation matrix."""
    w = math.sqrt(max(0.0, 1.0 + R[0, 0] + R[1, 1] + R[2, 2])) / 2.0
    x = math.copysign(math.sqrt(max(0.0, 1.0 + R[0, 0] - R[1, 1] - R[2, 2])) / 2.0,
                      R[2, 1] - R[1, 2])
    y = math.copysign(math.sqrt(max(0.0, 1.0 - R[0, 0] + R[1, 1] - R[2, 2])) / 2.0,
                      R[0, 2] - R[2, 0])
    z = math.copysign(math.sqrt(max(0.0, 1.0 - R[0, 0] - R[1, 1] + R[2, 2])) / 2.0,
                      R[1, 0] - R[0, 1])
    return x, y, z, w


def main(args=None):
    rclpy.init(args=args)
    node = TagDetector()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
