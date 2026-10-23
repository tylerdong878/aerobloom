import time

import cv2
import numpy as np
import rclpy
import torch
import torch.nn.functional as F
import yaml
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy
from sensor_msgs.msg import CameraInfo, CompressedImage, Image
from transformers import AutoModelForDepthEstimation

# Depth-Anything-V2 preprocessing: ImageNet normalization, sides a multiple of the ViT patch
MEAN = np.array([0.485, 0.456, 0.406], np.float32)
STD = np.array([0.229, 0.224, 0.225], np.float32)
PATCH = 14


class DepthEstimator(Node):
    """Turns the monocular Tello stream into an RGB-D camera for RTAB-Map.

    Each frame is undistorted, run through a metric depth network, and published
    as three messages sharing one header, so RTAB-Map can sync them exactly:

        vslam/rgb/image          sensor_msgs/Image rgb8, rectified
        vslam/depth/image        sensor_msgs/Image 16UC1, millimetres, 0 = invalid
        vslam/rgb/camera_info    rectified intrinsics (no distortion)
    """

    def __init__(self):
        super().__init__("depth_estimator")

        self.declare_parameter(
            "model", "depth-anything/Depth-Anything-V2-Metric-Indoor-Small-hf")
        self.declare_parameter("device", "auto")
        self.declare_parameter("inference_height", 0)
        self.declare_parameter("output_scale", 0.5)
        self.declare_parameter("max_depth", 10.0)
        self.declare_parameter("camera_info_file", "")

        device = self.get_parameter("device").value
        if device == "auto":
            device = "cuda" if torch.cuda.is_available() else "cpu"
        self.device_ = torch.device(device)
        self.dtype_ = torch.float16 if self.device_.type == "cuda" else torch.float32

        # Full 518 on CPU is ~1 fps, too slow for visual odometry to keep up
        self.inference_height_ = (self.get_parameter("inference_height").value
                                  or (518 if self.device_.type == "cuda" else 252))
        self.output_scale_ = self.get_parameter("output_scale").value
        self.max_depth_ = self.get_parameter("max_depth").value
        self.load_calibration(self.get_parameter("camera_info_file").value)

        name = self.get_parameter("model").value
        try:
            # The Tello's WiFi has no internet, so prefer the cached copy
            model = AutoModelForDepthEstimation.from_pretrained(name, local_files_only=True)
        except OSError:
            self.get_logger().info(f"{name} not cached, downloading")
            model = AutoModelForDepthEstimation.from_pretrained(name)
        self.model_ = model.to(self.device_, self.dtype_).eval()
        self.get_logger().info(
            f"{name} on {self.device_}, inference height {self.inference_height_}")

        self.rgb_pub_ = self.create_publisher(Image, "vslam/rgb/image", 5)
        self.depth_pub_ = self.create_publisher(Image, "vslam/depth/image", 5)
        self.info_pub_ = self.create_publisher(CameraInfo, "vslam/rgb/camera_info", 5)

        # Keep only the newest frame: inference is slower than the camera, and
        # working through a backlog would just add latency
        latest_only = QoSProfile(depth=1, reliability=ReliabilityPolicy.BEST_EFFORT)
        self.create_subscription(
            CompressedImage, "camera/image_raw/compressed", self.image_callback, latest_only)

        self.maps_ = {}
        self.frames_, self.since_ = 0, time.monotonic()

    def load_calibration(self, path):
        """camera_calibration's YAML format, so its output can be dropped in as-is."""
        if not path:
            raise ValueError("camera_info_file is required")
        with open(path) as f:
            calib = yaml.safe_load(f)
        self.calib_size_ = (calib["image_width"], calib["image_height"])
        self.K_ = np.array(calib["camera_matrix"]["data"], np.float64).reshape(3, 3)
        self.D_ = np.array(calib["distortion_coefficients"]["data"], np.float64)
        self.get_logger().info(f"Calibration from {path}")

    def rectify_maps(self, w, h):
        """Undistort maps from input size (w, h) to the scaled output size, cached per size."""
        if (w, h) not in self.maps_:
            K = self.K_.copy()
            K[:2] *= np.array([[w / self.calib_size_[0]], [h / self.calib_size_[1]]])
            out_w, out_h = round(w * self.output_scale_), round(h * self.output_scale_)
            new_K = K.copy()
            new_K[:2] *= self.output_scale_
            map1, map2 = cv2.initUndistortRectifyMap(
                K, self.D_, None, new_K, (out_w, out_h), cv2.CV_16SC2)
            self.maps_[(w, h)] = (map1, map2, new_K)
        return self.maps_[(w, h)]

    def image_callback(self, msg):
        bgr = cv2.imdecode(np.frombuffer(msg.data, np.uint8), cv2.IMREAD_COLOR)
        if bgr is None:
            return
        map1, map2, K = self.rectify_maps(bgr.shape[1], bgr.shape[0])
        rgb = cv2.cvtColor(cv2.remap(bgr, map1, map2, cv2.INTER_LINEAR), cv2.COLOR_BGR2RGB)

        depth = self.infer(rgb)
        depth[~np.isfinite(depth) | (depth > self.max_depth_)] = 0.0
        depth_mm = (depth * 1000.0).astype(np.uint16)

        h, w = depth.shape
        self.rgb_pub_.publish(image_msg(msg.header, rgb, "rgb8"))
        self.depth_pub_.publish(image_msg(msg.header, depth_mm, "16UC1"))
        self.info_pub_.publish(camera_info_msg(msg.header, w, h, K))

        self.frames_ += 1
        elapsed = time.monotonic() - self.since_
        if elapsed > 5.0:
            self.get_logger().info(f"depth at {self.frames_ / elapsed:.1f} fps")
            self.frames_, self.since_ = 0, time.monotonic()

    def infer(self, rgb):
        h, w = rgb.shape[:2]
        ih = self.inference_height_
        iw = max(PATCH, round(ih * w / h / PATCH) * PATCH)
        x = cv2.resize(rgb, (iw, ih), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
        x = torch.from_numpy((x - MEAN) / STD).permute(2, 0, 1)[None]
        with torch.inference_mode():
            pred = self.model_(pixel_values=x.to(self.device_, self.dtype_)).predicted_depth
            pred = F.interpolate(pred[:, None].float(), size=(h, w), mode="bilinear",
                                 align_corners=False)
        return pred[0, 0].cpu().numpy()


def image_msg(header, array, encoding):
    msg = Image()
    msg.header = header
    msg.height, msg.width = array.shape[:2]
    msg.encoding = encoding
    msg.is_bigendian = 0
    msg.step = array.strides[0]
    msg.data = np.ascontiguousarray(array).tobytes()
    return msg


def camera_info_msg(header, w, h, K):
    fx, fy, cx, cy = K[0, 0], K[1, 1], K[0, 2], K[1, 2]
    msg = CameraInfo()
    msg.header = header
    msg.width, msg.height = w, h
    msg.distortion_model = "plumb_bob"
    msg.d = [0.0] * 5
    msg.k = [fx, 0.0, cx, 0.0, fy, cy, 0.0, 0.0, 1.0]
    msg.r = [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0]
    msg.p = [fx, 0.0, cx, 0.0, 0.0, fy, cy, 0.0, 0.0, 0.0, 1.0, 0.0]
    return msg


def main(args=None):
    rclpy.init(args=args)
    node = DepthEstimator()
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
