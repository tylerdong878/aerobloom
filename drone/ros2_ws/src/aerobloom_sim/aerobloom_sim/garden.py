import json
import threading

import rclpy
from rcl_interfaces.msg import ParameterDescriptor, SetParametersResult
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile
from sim.caretaker import WEATHER, Garden, run
from std_msgs.msg import String

LATCHED = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL)


class GardenNode(Node):
    """The simulated garden (sim.caretaker): its clock, weather, snow and the beds'
    Caretakers. Its settings live here, in the sim, never in the dashboard.

        speed           int, simulated seconds per real second, 0 pauses (default 60)
        weather         normal, rainy, drought or heatwave
        temp_offset_c   added to the air temperature, -15..15
        garden/jump     std_msgs/String in: spring, summer, autumn, winter, or +<hours>h
        garden/state    std_msgs/String out: Garden.state() as JSON, 5 times a second, for
                        the renderers (latched)

    The sim window's keys set them, or:
        ros2 param set /garden weather rainy
        ros2 topic pub --once /garden/jump std_msgs/String "{data: winter}"

    It posts the Caretakers' sensor readings to the dashboard backend like the real ESP32s,
    so the watering loop runs, and keeps going quietly without one.
    """

    def __init__(self):
        super().__init__("garden")
        self.declare_parameter("backend", "http://localhost:8000")
        self.declare_parameter("speed", 60, ParameterDescriptor(
            description="Simulated seconds per real second; 0 pauses, 8760 is a year an hour"))
        self.declare_parameter("weather", "normal", ParameterDescriptor(
            description=", ".join(WEATHER)))
        self.declare_parameter("temp_offset_c", 0.0, ParameterDescriptor(
            description="Added to the air temperature, -15..15", dynamic_typing=True))
        self.garden_ = Garden(self.get_parameter("speed").value,
                              self.get_parameter("weather").value,
                              float(self.get_parameter("temp_offset_c").value))
        self.add_on_set_parameters_callback(self.on_parameters)
        self.state_pub_ = self.create_publisher(String, "garden/state", LATCHED)
        self.create_subscription(String, "garden/jump", self.on_jump, 10)
        self.stop_ = threading.Event()
        self.runner_ = threading.Thread(
            target=run, args=(self.garden_, self.get_parameter("backend").value),
            kwargs={"stop": self.stop_, "show": self.show, "log": self.get_logger().info},
            daemon=True)
        self.runner_.start()

    def on_parameters(self, params):
        changes = {}
        for p in params:
            if p.name == "speed":
                changes["speed"] = p.value
            elif p.name == "weather":
                changes["weather"] = p.value
            elif p.name == "temp_offset_c":
                changes["temp_offset_c"] = float(p.value)
        try:
            self.garden_.set(**changes)
        except (ValueError, TypeError) as exc:
            return SetParametersResult(successful=False, reason=str(exc))
        if changes:
            self.get_logger().info(", ".join(f"{k} {v}" for k, v in changes.items()))
        return SetParametersResult(successful=True)

    def on_jump(self, msg):
        try:
            clock = self.garden_.jump(msg.data.strip())
        except ValueError as exc:
            self.get_logger().warn(str(exc))
            return
        self.get_logger().info(f"Jumped to {clock:%Y-%m-%d %H:%M}")

    def show(self, state):
        self.state_pub_.publish(String(data=json.dumps(state)))

    def destroy_node(self):
        self.stop_.set()
        self.runner_.join(timeout=3)
        super().destroy_node()


def main(args=None):
    rclpy.init(args=args)
    node = GardenNode()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()
