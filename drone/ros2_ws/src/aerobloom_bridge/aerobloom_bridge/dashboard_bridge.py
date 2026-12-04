import json
import os
import queue
import select
import threading
import time
from pathlib import Path

import rclpy
import websocket  # websocket-client (apt python3-websocket)
import yaml
from aerobloom_interfaces.action import InspectPlant
from aerobloom_interfaces.msg import TelloState
from ament_index_python.packages import get_package_share_directory
from rclpy.action import ActionClient
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import CompressedImage

RETRY_EVERY = 2.0      # s between reconnect attempts
TELEMETRY_EVERY = 1.0  # s
TELEMETRY_STALE = 3.0  # s without a state packet before the drone counts as gone quiet
TIMEOUT = 3.0          # s for connecting and for each send


class DashboardBridge(Node):
    """Streams the camera and Tello state to the dashboard backend (app/backend).

    Opens a WebSocket to <backend>/api/drone/ws, signed in with the drone's device token
    from AEROBLOOM_DEVICE_TOKEN, and sends each new camera frame as a
    binary message (the compressed topic is already JPEG, so it goes out as is), and
    the Tello's state (battery, height, temperatures, attitude, speed...) as JSON text
    once a second. The
    backend serves the frames to the dashboard as MJPEG.

    Sending happens on its own thread: callbacks only keep the latest frame and state,
    so a slow or missing backend never holds up the executor. The thread reconnects
    whenever the backend restarts, so either can be started first.

    The dashboard can also send the drone to inspect a bed: {"inspect": {"bed_id"}} runs
    the inspector's inspect_plant on each plant tag_roles.yaml puts in that bed, one after
    another, and {"cancel": {}} stops it. Progress goes back as {"mission": {"bed_id",
    "plant_id", "state", "progress", "active", "success", "error"}}.
    """

    def __init__(self):
        super().__init__("dashboard_bridge")
        self.declare_parameter("backend", "http://localhost:8000")
        self.declare_parameter("fps", 15.0)  # the camera publishes 30
        self.declare_parameter("tag_roles_file", "")
        backend = self.get_parameter("backend").value
        self.url_ = backend.replace("http", "ws", 1).rstrip("/") + "/api/drone/ws"
        token = os.environ.get("AEROBLOOM_DEVICE_TOKEN")
        if not token:
            self.get_logger().warn(
                "AEROBLOOM_DEVICE_TOKEN isn't set, so the backend will refuse the stream. "
                "Get one with issue_device_token.py in app/backend.")
        self.headers_ = [f"Authorization: Bearer {token}"] if token else []
        self.period_ = 1.0 / self.get_parameter("fps").value

        self.jpeg_ = None
        self.telemetry_ = None
        self.telemetry_at_ = 0.0  # time.monotonic() of the last state from the drone

        roles = self.get_parameter("tag_roles_file").value or str(
            Path(get_package_share_directory("aerobloom_bringup")) / "config" / "tag_roles.yaml")
        plants = (yaml.safe_load(Path(roles).read_text()) or {}).get("plants") or {}
        self.plants_ = {}  # bed_id -> its plant ids, in tag_roles.yaml order
        for plant, role in plants.items():
            if role.get("bed_id") is not None:
                self.plants_.setdefault(int(role["bed_id"]), []).append(plant)
        self.inspect_ = ActionClient(self, InspectPlant, "inspect_plant")
        self.commands_ = queue.Queue()  # from the backend, run on the executor
        self.mission_ = None            # what the backend last heard, as a JSON string
        self.queue_ = []                # plants still to inspect in this mission
        self.goal_ = None
        self.create_timer(0.2, self.command_callback)

        self.create_subscription(
            CompressedImage, "camera/image_raw/compressed", self.image_callback,
            qos_profile_sensor_data)  # best effort, like the publisher
        self.create_subscription(TelloState, "tello/state", self.state_callback, 10)

        self.stopping_ = threading.Event()
        self.thread_ = threading.Thread(target=self.run, daemon=True)
        self.thread_.start()

    def image_callback(self, msg):
        self.jpeg_ = bytes(msg.data)

    def state_callback(self, msg):
        self.telemetry_at_ = time.monotonic()
        self.telemetry_ = json.dumps({
            "battery_pct": msg.bat,
            "height_cm": msg.h,
            "flight_time_s": msg.time,
            "temp_low_c": msg.templ,
            "temp_high_c": msg.temph,
            "tof_cm": msg.tof,
            "baro_m": round(msg.baro, 2),
            "pitch_deg": msg.pitch,
            "roll_deg": msg.roll,
            "yaw_deg": msg.yaw,
            # dm/s from the Tello
            "speed_x_ms": msg.vgx / 10,
            "speed_y_ms": msg.vgy / 10,
            "speed_z_ms": msg.vgz / 10,
            # mg from the Tello; about 1000 down at rest
            "accel_x_g": round(msg.agx / 1000, 3),
            "accel_y_g": round(msg.agy / 1000, 3),
            "accel_z_g": round(msg.agz / 1000, 3),
        })

    # Inspection flights: commands come in on the WebSocket thread and run here

    def command_callback(self):
        while not self.commands_.empty():
            command = self.commands_.get()
            if "inspect" in command:
                self.start(int(command["inspect"]["bed_id"]))
            elif "cancel" in command:
                self.cancel()

    def report(self, bed_id, state, active, plant=None, progress=0.0, success=None, error=None):
        self.mission_ = json.dumps({"mission": {
            "bed_id": bed_id, "plant_id": plant, "state": state, "progress": progress,
            "active": active, "success": success, "error": error}})

    def start(self, bed_id):
        plants = self.plants_.get(bed_id)
        if not plants:
            self.report(bed_id, "FAILED", False, success=False,
                        error=f"No plant in tag_roles.yaml has bed_id {bed_id}")
        elif not self.inspect_.server_is_ready():
            self.report(bed_id, "FAILED", False, success=False,
                        error="The inspector isn't running")
        else:
            self.bed_, self.queue_ = bed_id, list(plants)
            self.get_logger().info(f"Dashboard: inspect bed {bed_id} ({', '.join(plants)})")
            self.next_plant()

    def next_plant(self):
        plant = self.queue_.pop(0)
        self.report(self.bed_, "STARTING", True, plant)
        future = self.inspect_.send_goal_async(
            InspectPlant.Goal(plant_id=plant),
            feedback_callback=lambda fb, p=plant: self.report(
                self.bed_, fb.feedback.state, True, p, float(fb.feedback.progress)))
        future.add_done_callback(lambda f, p=plant: self.accepted(f, p))

    def accepted(self, future, plant):
        handle = future.result()
        if not handle.accepted:
            self.queue_ = []
            self.report(self.bed_, "FAILED", False, plant, success=False,
                        error="The inspector is busy")
            return
        self.goal_ = handle
        handle.get_result_async().add_done_callback(lambda f, p=plant: self.finished(f, p))

    def finished(self, future, plant):
        self.goal_ = None
        result = future.result().result
        if result.success and self.queue_:
            self.next_plant()
            return
        self.queue_ = []
        self.report(self.bed_, "DONE" if result.success else "FAILED", False, plant, 1.0,
                    result.success, result.error or None)
        self.get_logger().info(
            f"Dashboard: bed {self.bed_} {'inspected' if result.success else result.error}")

    def cancel(self):
        self.queue_ = []
        if self.goal_ is not None:
            self.get_logger().info("Dashboard: inspection cancelled")
            self.goal_.cancel_goal_async()

    def run(self):
        problem = None
        while not self.stopping_.is_set():
            ws = None
            try:
                ws = websocket.create_connection(self.url_, timeout=TIMEOUT, header=self.headers_)
                self.get_logger().info(f"Streaming to {self.url_}")
                problem = None
                self.stream(ws)
            except (OSError, websocket.WebSocketException) as exc:
                # Once per distinct problem, so a backend that isn't up doesn't flood the log
                if str(exc) != problem:
                    self.get_logger().warn(
                        f"No dashboard at {self.url_} ({exc or type(exc).__name__}), "
                        f"retrying every {RETRY_EVERY:.0f} s")
                    problem = str(exc)
            finally:
                if ws is not None:
                    ws.close()
            self.stopping_.wait(RETRY_EVERY)

    def stream(self, ws):
        sent = None
        next_telemetry = 0.0
        mission = None
        while not self.stopping_.is_set():
            started = time.monotonic()
            # Only new frames: if the camera stops, the backend sees the stream stop too
            # rather than a frozen frame it would take for a live one
            jpeg = self.jpeg_
            if jpeg is not None and jpeg is not sent:
                ws.send_binary(jpeg)
                sent = jpeg
            # Only fresh state, the same way: a drone that's gone quiet shows as stalled
            # instead of repeating its last battery and height
            telemetry = self.telemetry_
            fresh = started - self.telemetry_at_ < TELEMETRY_STALE
            if telemetry is not None and fresh and started >= next_telemetry:
                ws.send(telemetry)
                next_telemetry = started + TELEMETRY_EVERY
            if self.mission_ is not mission:
                mission = self.mission_
                ws.send(mission)
            # The backend pings every 20 s and drops a connection that doesn't answer;
            # websocket-client only answers while reading. Text frames are commands.
            while select.select([ws.sock], [], [], 0)[0]:
                opcode, data = ws.recv_data(control_frame=True)
                if opcode == websocket.ABNF.OPCODE_TEXT:
                    self.commands_.put(json.loads(data))
            self.stopping_.wait(max(0.0, started + self.period_ - time.monotonic()))

    def destroy_node(self):
        self.stopping_.set()
        self.thread_.join(timeout=TIMEOUT)
        super().destroy_node()


def main(args=None):
    rclpy.init(args=args)
    node = DashboardBridge()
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
