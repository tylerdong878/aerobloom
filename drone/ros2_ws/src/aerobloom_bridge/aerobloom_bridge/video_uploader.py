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

    Finds them from video_recorder's inspection.json ("status": "recorded", or with live
    "recording" too, while the drone is still taking them) and POSTs each photo to
    <backend>/api/beds/<bed_id>/inspections, the bed its plant belongs to in
    tag_roles.yaml, where SAM 3 outlines the plants and the dashboard shows it. Each POST
    carries the drone's device token. What the backend said about each photo goes into
    upload.json next to it as it's accepted, so a restart doesn't upload it twice (the
    recorder owns inspection.json; recordings in the older flat layout keep it in their
    sidecar); once the recording is finished and every photo done it says "status":
    "uploaded". The video stays local (the backend takes photos only). Photos the backend
    finds no plants in are marked and not retried. Failures are retried with backoff;
    plants without a bed_id are skipped until they get one.
    """

    def __init__(self, media_dir, backend, bed_for, log, token=None, post=requests.post,
                 live=False):
        self.media_dir, self.backend = Path(media_dir), backend.rstrip("/")
        self.bed_for, self.log, self.post, self.live = bed_for, log, post, live
        self.headers = {"Authorization": f"Bearer {token}"} if token else {}
        self.retry_ = {}   # sidecar path -> (failures, next attempt, last problem)
        self.finished_ = {}  # sidecar path -> its upload summary, once done

    def pending(self):
        found = []
        # A folder per recording (<plant>/<time>/inspection.json), and the older flat
        # <plant>/<time>.json
        for sidecar in sorted([*self.media_dir.glob("*/*/inspection.json"),
                               *self.media_dir.glob("*/*.json")]):
            try:
                data = json.loads(sidecar.read_text())
            except (OSError, json.JSONDecodeError):
                continue
            wanted = ("recorded", "recording") if self.live else ("recorded",)
            if data.get("status") in wanted and not self.progress(sidecar, data)[1]:
                found.append((sidecar, data))
        return found

    @staticmethod
    def flat(sidecar):
        return sidecar.name != "inspection.json"

    def progress(self, sidecar, data):
        """({photo file: what the backend said}, whether the whole recording is done)."""
        if self.flat(sidecar):
            marks = {p["file"]: {k: p[k] for k in ("inspection_id", "skipped") if k in p}
                     for p in data.get("photos") or [] if "inspection_id" in p or "skipped" in p}
            return marks, data.get("status") == "uploaded"
        try:
            up = json.loads(sidecar.with_name("upload.json").read_text())
        except (OSError, json.JSONDecodeError):
            up = {}
        return up.get("photos") or {}, up.get("status") == "uploaded"

    def record(self, sidecar, data, marks, summary=None):
        if self.flat(sidecar):
            for photo in data.get("photos") or []:
                photo.update(marks.get(photo["file"], {}))
            if summary is not None:
                data["status"], data["upload"] = "uploaded", summary
            self.save(sidecar, data)
            return
        up = {"photos": marks}
        if summary is not None:
            up.update(status="uploaded", upload=summary)
        self.save(sidecar.with_name("upload.json"), up)

    def label(self, sidecar):
        return str(sidecar.parent.relative_to(self.media_dir) if sidecar.name == "inspection.json"
                   else sidecar.relative_to(self.media_dir).with_suffix(""))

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
        marks, _ = self.progress(sidecar, data)
        for photo in photos:
            if photo["file"] in marks:
                continue
            path = sidecar.with_name(photo["file"])
            if not path.is_file():
                marks[photo["file"]] = {"skipped": "file missing"}
                self.record(sidecar, data, marks)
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
                marks[photo["file"]] = {"skipped": detail(r)}
                self.log(f"{path.name}: {detail(r)}", "warn")
            elif r.status_code != 201:
                return self.failed(sidecar, now, f"{url} answered {r.status_code}: {detail(r)}",
                                   slow=400 <= r.status_code < 500)
            else:
                marks[photo["file"]] = {"inspection_id": r.json().get("id")}
                if data.get("status") == "recording":
                    self.log(f"Uploaded {path.name} of {plant} to bed {bed}", "info")
            self.record(sidecar, data, marks)
        self.retry_.pop(sidecar, None)
        if data.get("status") == "recording":
            return False   # more photos may come; finished once the recorder says so

        ids = [marks[p["file"]]["inspection_id"] for p in photos
               if "inspection_id" in marks.get(p["file"], {})]
        summary = {"bed_id": bed, "inspection_ids": ids,
                   "uploaded_at": datetime.now().astimezone().isoformat(timespec="seconds")}
        self.record(sidecar, data, marks, summary)
        self.finished_[sidecar] = summary
        if photos:
            self.log(f"Uploaded {len(ids)} of {len(photos)} photos of {plant} to bed {bed}",
                     "info")
        else:
            self.log(f"{self.label(sidecar)} has no photos, video kept locally",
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
            self.log(f"Can't upload {self.label(sidecar)} yet: {problem}; "
                     f"retrying every {wait:.0f} s or so", "warn")
        return False


def detail(r):
    try:
        return r.json().get("detail", r.text)
    except ValueError:
        return r.text


class VideoUploader(Node):
    """Uploads inspection photos to the dashboard (see Uploads).

    With live (default) each photo goes up as soon as it's taken. live:=false waits while
    inspection/active says an inspection is running, so uploads happen after landing:
    SAM 3 then doesn't share the GPU with the depth network mid-flight. Each finished
    inspection is reported on inspection/uploaded (JSON: plant_id, bed_id, inspection_ids,
    uploaded_at) for anything on the ROS side that cares.
    """

    def __init__(self):
        super().__init__("video_uploader")
        self.declare_parameter("backend", "http://localhost:8000")
        self.declare_parameter("media_dir", str(MEDIA_DIR))
        self.declare_parameter("tag_roles_file", "")
        self.declare_parameter("period", 1.0)
        self.declare_parameter("live", True)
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
                                token=token, live=self.get_parameter("live").value)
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
            if not self.uploads_.live and time.monotonic() < self.inspecting_until_:
                continue
            try:
                for sidecar in self.uploads_.run_once():
                    data = json.loads(sidecar.read_text())
                    self.uploaded_pub_.publish(String(data=json.dumps(
                        {"plant_id": data.get("plant_id"),
                         **self.uploads_.finished_.pop(sidecar, {})})))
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
