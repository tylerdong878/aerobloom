import json
import re
import signal
import subprocess
import time
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
import rclpy
from aerobloom_interfaces.srv import StartRecording
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import CompressedImage
from std_srvs.srv import Trigger

from .video import VideoWriter

# Resolves into src/ because the workspace is built with --symlink-install
MEDIA_DIR = Path(__file__).resolve().parents[3] / "media" / "inspections"


class VideoRecorder(Node):
    """Films the camera feed on request, for the inspector.

        record/start   StartRecording: name (e.g. plant_1) and metadata JSON
        record/snapshot  std_srvs/Trigger, while recording: saves the current frame as a
                         JPEG; message is its path
        record/stop    std_srvs/Trigger; message is the video's path

    Each recording gets its own folder, media_dir/<name>/<time>/: video.mp4 (see
    video.py), the snapshots as photo_<n>.jpg, and inspection.json with the metadata,
    timing, frame counts, the photos and "status": "recorded". inspection.json is written
    after each photo too ("status": "recording"), so the uploader can send them live; if
    the video fails, the photos are still kept ("video_error"). The bridge's video_uploader picks the photos up from
    the sidecars. With `bag`, a rosbag of the camera,
    TF and Tello state is recorded alongside. A recording nobody stops ends itself after
    max_duration.
    """

    def __init__(self):
        super().__init__("video_recorder")
        self.declare_parameter("media_dir", str(MEDIA_DIR))
        self.declare_parameter("crf", 20)               # x264 quality; lower is better and bigger
        self.declare_parameter("max_duration", 180.0)   # s
        self.declare_parameter("bag", False)
        self.declare_parameter("snapshot_max_age", 1.0)  # s; refuse a frame older than this
        self.declare_parameter("bag_topics", ["/camera/image_raw/compressed", "/tf",
                                              "/tf_static", "/tello/state", "/tags/detections",
                                              "/cmd_vel"])

        self.create_subscription(CompressedImage, "camera/image_raw/compressed",
                                 self.image_callback, qos_profile_sensor_data)
        self.create_service(StartRecording, "record/start", self.start_callback)
        self.create_service(Trigger, "record/snapshot", self.snapshot_callback)
        self.create_service(Trigger, "record/stop", self.stop_callback)
        self.create_timer(1.0, self.check_duration)
        self.rec_ = None
        self.get_logger().info(f"Videos go to {self.get_parameter('media_dir').value}")

    def start_callback(self, req, res):
        if self.rec_ is not None:
            res.success, res.message = False, f"Already recording {self.rec_['path']}"
            return res
        try:
            metadata = json.loads(req.metadata) if req.metadata else {}
        except json.JSONDecodeError as e:
            res.success, res.message = False, f"metadata isn't JSON: {e}"
            return res
        name = re.sub(r"[^A-Za-z0-9_.-]", "_", req.name) or "video"
        started = datetime.now()
        folder = Path(self.get_parameter("media_dir").value) / name / f"{started:%Y%m%d-%H%M%S}"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "video.mp4"
        self.rec_ = {"path": path, "name": name, "metadata": metadata, "started": started,
                     "since": time.monotonic(), "writer": None, "bag": None,
                     "jpeg": None, "photos": []}
        if self.get_parameter("bag").value:
            bag = folder / "bag"
            self.rec_["bag"] = subprocess.Popen(
                ["ros2", "bag", "record", "-o", str(bag)]
                + list(self.get_parameter("bag_topics").value),
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.rec_["bag_path"] = bag
        self.get_logger().info(f"Recording {path}")
        res.success, res.message, res.path = True, "Recording", str(path)
        return res

    def image_callback(self, msg):
        rec = self.rec_
        if rec is None:
            return
        rec["jpeg"] = (bytes(msg.data), time.monotonic())  # already JPEG; saved as is
        frame = cv2.imdecode(np.frombuffer(msg.data, np.uint8), cv2.IMREAD_COLOR)
        if frame is None:
            return
        if rec["writer"] is None:
            h, w = frame.shape[:2]
            rec["writer"] = VideoWriter(rec["path"], w, h, crf=self.get_parameter("crf").value)
        elif frame.shape[1::-1] != rec["writer"].size:
            # A camera switch mid-recording; keep the video one size
            frame = cv2.resize(frame, rec["writer"].size, interpolation=cv2.INTER_LINEAR)
        rec["writer"].write(frame, msg.header.stamp.sec + msg.header.stamp.nanosec * 1e-9)

    def snapshot_callback(self, _, res):
        rec = self.rec_
        if rec is None:
            res.success, res.message = False, "Not recording"
            return res
        if rec["jpeg"] is None or time.monotonic() - rec["jpeg"][1] > self.get_parameter(
                "snapshot_max_age").value:
            res.success, res.message = False, "No recent camera frame"
            return res
        path = rec["path"].with_name(f"photo_{len(rec['photos']) + 1}.jpg")
        path.write_bytes(rec["jpeg"][0])
        rec["photos"].append({"file": path.name,
                              "taken_at": datetime.now().astimezone().isoformat(
                                  timespec="milliseconds")})
        self.write_sidecar(rec, {"status": "recording"})
        self.get_logger().info(f"Photo {path}")
        res.success, res.message = True, str(path)
        return res

    def stop_callback(self, _, res):
        if self.rec_ is None:
            res.success, res.message = False, "Not recording"
            return res
        res.success, res.message = self.finish()
        return res

    def check_duration(self):
        if self.rec_ and time.monotonic() - self.rec_["since"] > self.get_parameter(
                "max_duration").value:
            self.get_logger().warn("Recording ran past max_duration, stopping it")
            self.finish()

    def finish(self):
        """Close the video and write its sidecar. Returns (success, path or error)."""
        rec, self.rec_ = self.rec_, None
        if rec["bag"] is not None:
            rec["bag"].send_signal(signal.SIGINT)
            try:
                rec["bag"].wait(timeout=10)
            except subprocess.TimeoutExpired:
                rec["bag"].kill()
        writer = rec["writer"]
        if writer is None:
            self.get_logger().error("No camera frames arrived while recording")
            self.write_sidecar(rec, {"status": "recorded", "video": None,
                                     "video_error": "no camera frames"})
            return False, "No camera frames arrived while recording"
        error = writer.close()
        if error or writer.written == 0:
            self.get_logger().error(f"Video {rec['path']} failed: {error or 'no frames'}")
            self.write_sidecar(rec, {"status": "recorded", "video": None,
                                     "video_error": error or "no frames"})
            return False, f"Encoding failed: {error or 'no frames'}"
        duration = writer.duration()
        sidecar = {
            "video": rec["path"].name,
            "duration_s": round(duration, 2),
            "frames": writer.written,
            "dropped_frames": writer.dropped,
            "fps": round(writer.written / duration, 1) if duration > 0 else 0.0,
            "width": writer.size[0],
            "height": writer.size[1],
            "codec": "h264",
            "status": "recorded",
        }
        if rec["bag"] is not None:
            sidecar["bag"] = rec["bag_path"].name
        self.write_sidecar(rec, sidecar)
        self.get_logger().info(
            f"Saved {rec['path']} ({duration:.1f} s, {writer.written} frames, "
            f"{writer.dropped} dropped)")
        return True, str(rec["path"])

    @staticmethod
    def write_sidecar(rec, fields):
        sidecar = {**rec["metadata"], "name": rec["name"],
                   "recorded_at": rec["started"].astimezone().isoformat(timespec="seconds"),
                   **fields, "photos": rec["photos"]}
        # Replaced in one step: the uploader may be reading it mid-flight
        path = rec["path"].with_name("inspection.json")
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(sidecar, indent=2))
        tmp.replace(path)

    def destroy_node(self):
        if self.rec_ is not None:
            self.finish()
        super().destroy_node()


def main(args=None):
    rclpy.init(args=args)
    node = VideoRecorder()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
