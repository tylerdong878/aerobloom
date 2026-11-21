import json
import os
import select
import threading
import time

import rclpy
import websocket  # websocket-client (apt python3-websocket)
from aerobloom_interfaces.msg import TelloState
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import CompressedImage

RETRY_EVERY = 2.0      # s between reconnect attempts
TELEMETRY_EVERY = 1.0  # s
TIMEOUT = 3.0          # s for connecting and for each send


class DashboardBridge(Node):
    """Streams the camera and Tello state to the dashboard backend (app/backend).

    Opens a WebSocket to <backend>/api/drone/ws, signed in with the drone's device token
    from AEROBLOOM_DEVICE_TOKEN, and sends each new camera frame as a
    binary message (the compressed topic is already JPEG, so it goes out as is), and
    {"battery_pct", "height_cm", "flight_time_s"} as JSON text once a second. The
    backend serves the frames to the dashboard as MJPEG.

    Sending happens on its own thread: callbacks only keep the latest frame and state,
    so a slow or missing backend never holds up the executor. The thread reconnects
    whenever the backend restarts, so either can be started first.
    """

    def __init__(self):
        super().__init__("dashboard_bridge")
        self.declare_parameter("backend", "http://localhost:8000")
        self.declare_parameter("fps", 15.0)  # the camera publishes 30
        backend = self.get_parameter("backend").value
        self.url_ = backend.replace("http", "ws", 1).rstrip("/") + "/api/drone/ws"
        self.period_ = 1.0 / self.get_parameter("fps").value
        token = os.environ.get("AEROBLOOM_DEVICE_TOKEN")
        if not token:
            self.get_logger().warn(
                "AEROBLOOM_DEVICE_TOKEN isn't set, so the backend will refuse the stream. "
                "Get one with issue_device_token.py in app/backend.")
        self.headers_ = [f"Authorization: Bearer {token}"] if token else []

        self.jpeg_ = None
        self.telemetry_ = None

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
        self.telemetry_ = json.dumps(
            {"battery_pct": msg.bat, "height_cm": msg.h, "flight_time_s": msg.time})

    def run(self):
        problem = None
        while not self.stopping_.is_set():
            ws = None
            try:
                ws = websocket.create_connection(
                    self.url_, timeout=TIMEOUT, header=self.headers_)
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
        while not self.stopping_.is_set():
            started = time.monotonic()
            # Only new frames: if the camera stops, the backend sees the stream stop too
            # rather than a frozen frame it would take for a live one
            jpeg = self.jpeg_
            if jpeg is not None and jpeg is not sent:
                ws.send_binary(jpeg)
                sent = jpeg
            telemetry = self.telemetry_
            if telemetry is not None and started >= next_telemetry:
                ws.send(telemetry)
                next_telemetry = started + TELEMETRY_EVERY
            # The backend pings every 20 s and drops a connection that doesn't answer;
            # websocket-client only answers while reading
            while select.select([ws.sock], [], [], 0)[0]:
                ws.recv_data(control_frame=True)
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
