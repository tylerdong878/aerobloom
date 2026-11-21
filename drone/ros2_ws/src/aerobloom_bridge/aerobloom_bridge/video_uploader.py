import json
import os
import threading
import time
from datetime import datetime
from pathlib import Path

import rclpy
import requests
import yaml
from ament_index_python.packages import get_package_share_directory
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from std_msgs.msg import Bool, String

# Resolves into src/ because the workspace is built with --symlink-install
MEDIA_DIR = Path(__file__).resolve().parents[3] / "media" / "inspections"
FIRST_RETRY = 10.0   # s, doubling after each failure
LAST_RETRY = 300.0
TIMEOUT = 300.0      # s for one photo; the backend's first one also waits for SAM 3 to load


class Uploads:
    """Uploads inspection photos to the dashboard backend. No ROS here.

    Finds them from video_recorder's sidecars (<time>.json with "status": "recorded" and
    a "photos" list) and POSTs each photo to <backend>/api/beds/<bed_id>/inspections, the
    bed its plant belongs to in tag_roles.yaml, where SAM 3 outlines the plants and the
    dashboard shows it. Each POST carries the drone's device token. Each photo's inspection id goes into the sidecar as it is
    accepted, so a restart doesn't upload it twice; once every photo is done the sidecar
    gets "status": "uploaded". The video stays local (the backend takes photos only).
    Photos the backend finds no plants in are marked and not retried. Failures are retried
    with backoff; plants without a bed_id are skipped until they get one.
    """

    def __init__(self, media_dir, backend, bed_for, log, token=None, post=requests.post):
        self.media_dir, self.backend = Path(media_dir), backend.rstrip("/")
        self.bed_for, self.log, self.post = bed_for, log, post
        self.headers = {"Authorization": f"Bearer {token}"} if token else {}
        self.retry_ = {}   # sidecar path -> (failures, next attempt, last problem)

    def pending(self):
        found = []
        for sidecar in sorted(self.media_dir.glob("*/*.json")):
            try:
                data = json.loads(sidecar.read_text())
            except (OSError, json.JSONDecodeError):
                continue
            if data.get("status") == "recorded":
                found.append((sidecar, data))
        return found

    def run_once(self, now=None):
        """Try every pending inspection that is due; returns the sidecars finished."""
        now = time.monotonic() if now is None else now
        done = []
        for sidecar, data in self.pending():
            _, due, _ = self.retry_.get(sidecar, (0, 0.0, None))
            if now >= due and self.upload(sidecar, data, now):
                done.append(sidecar)
        return done

    def upload(self, sidecar, data, now):
        """Upload what's left of one inspection; True once all of it is done."""
        plant = data.get("plant_id") or data.get("name")
        bed = self.bed_for(plant)
        photos = data.get("photos") or []
        if bed is None and photos:
            return self.failed(sidecar, now, f"{plant} has no bed_id in tag_roles.yaml", slow=True)
        url = f"{self.backend}/api/beds/{bed}/inspections"
        for photo in photos:
            if "inspection_id" in photo or "skipped" in photo:
                continue
            path = sidecar.with_name(photo["file"])
            if not path.is_file():
                photo["skipped"] = "file missing"
                self.save(sidecar, data)
                continue
            try:
                with open(path, "rb") as f:
                    r = self.post(url, files={"image": (path.name, f, "image/jpeg")},
                                  data={"taken_at": photo.get("taken_at", "")},
                                  headers=self.headers, timeout=TIMEOUT)
            except requests.RequestException as e:
                return self.failed(sidecar, now,
                                   f"no backend at {self.backend} ({type(e).__name__})")
            if r.status_code == 422:
                photo["skipped"] = detail(r)
                self.log(f"{path.name}: {photo['skipped']}", "warn")
            elif r.status_code != 201:
                return self.failed(sidecar, now, f"{url} answered {r.status_code}: {detail(r)}",
                                   slow=400 <= r.status_code < 500)
            else:
                photo["inspection_id"] = r.json().get("id")
            self.save(sidecar, data)

        ids = [p["inspection_id"] for p in photos if "inspection_id" in p]
        data["status"] = "uploaded"
        data["upload"] = {"bed_id": bed, "inspection_ids": ids,
                          "uploaded_at": datetime.now().astimezone().isoformat(timespec="seconds")}
        self.save(sidecar, data)
        self.retry_.pop(sidecar, None)
        if photos:
            self.log(f"Uploaded {len(ids)} of {len(photos)} photos of {plant} to bed {bed}",
                     "info")
        else:
            self.log(f"{sidecar.parent.name}/{sidecar.stem} has no photos, video kept locally",
                     "info")
        return True

    @staticmethod
    def save(sidecar, data):
        tmp = sidecar.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, indent=2))
        tmp.replace(sidecar)

    def failed(self, sidecar, now, problem, slow=False):
        failures, _, last = self.retry_.get(sidecar, (0, 0.0, None))
        failures += 1
        wait = LAST_RETRY if slow else min(LAST_RETRY, FIRST_RETRY * 2 ** (failures - 1))
        self.retry_[sidecar] = (failures, now + wait, problem)
        if problem != last:  # once per distinct problem, not every retry
            self.log(f"Can't upload {sidecar.parent.name}/{sidecar.stem} yet: {problem}; "
                     f"retrying every {wait:.0f} s or so", "warn")
        return False


def detail(r):
    try:
        return r.json().get("detail", r.text)
    except ValueError:
        return r.text


class VideoUploader(Node):
    """Uploads inspection photos to the dashboard once the drone is done flying (see Uploads).

    Waits while inspection/active says an inspection is running, so uploads happen after
    landing. Each finished inspection is reported on inspection/uploaded (JSON: plant_id,
    bed_id, inspection_ids, uploaded_at) for anything on the ROS side that cares.
    """

    def __init__(self):
        super().__init__("video_uploader")
        self.declare_parameter("backend", "http://localhost:8000")
        self.declare_parameter("media_dir", str(MEDIA_DIR))
        self.declare_parameter("tag_roles_file", "")
        self.declare_parameter("period", 5.0)
        roles = self.get_parameter("tag_roles_file").value or str(
            Path(get_package_share_directory("aerobloom_bringup")) / "config" / "tag_roles.yaml")
        self.roles_file_ = Path(roles)

        token = os.environ.get("AEROBLOOM_DEVICE_TOKEN")
        if not token:
            self.get_logger().warn(
                "AEROBLOOM_DEVICE_TOKEN isn't set, so the backend will refuse uploads. "
                "Get one with issue_device_token.py in app/backend.")
        self.uploads_ = Uploads(self.get_parameter("media_dir").value,
                                self.get_parameter("backend").value, self.bed_for, self.log,
                                token=token)
        self.uploaded_pub_ = self.create_publisher(String, "inspection/uploaded", 10)
        self.inspecting_until_ = 0.0
        self.create_subscription(Bool, "inspection/active", self.active_callback, 10)

        self.stopping_ = threading.Event()
        self.thread_ = threading.Thread(target=self.run, daemon=True)
        self.thread_.start()

    def bed_for(self, plant):
        # Read every time, so a bed_id filled in later is picked up without a restart
        try:
            plants = (yaml.safe_load(self.roles_file_.read_text()) or {}).get("plants") or {}
        except OSError:
            return None
        return (plants.get(plant) or {}).get("bed_id")

    def log(self, text, level):
        # One call site per severity: rclpy refuses a call site that changes severity
        if level == "warn":
            self.get_logger().warn(text)
        elif level == "error":
            self.get_logger().error(text)
        else:
            self.get_logger().info(text)

    def active_callback(self, msg):
        self.inspecting_until_ = time.monotonic() + 1.5 if msg.data else 0.0

    def run(self):
        period = self.get_parameter("period").value
        while not self.stopping_.wait(period):
            if time.monotonic() < self.inspecting_until_:
                continue
            try:
                for sidecar in self.uploads_.run_once():
                    data = json.loads(sidecar.read_text())
                    self.uploaded_pub_.publish(String(data=json.dumps(
                        {"plant_id": data.get("plant_id"), **data["upload"]})))
            except Exception as exc:  # keep uploading the rest; this one is retried next time
                self.get_logger().error(f"Upload pass failed: {exc!r}")

    def destroy_node(self):
        self.stopping_.set()
        self.thread_.join(timeout=TIMEOUT)
        super().destroy_node()


def main(args=None):
    rclpy.init(args=args)
    node = VideoUploader()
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
