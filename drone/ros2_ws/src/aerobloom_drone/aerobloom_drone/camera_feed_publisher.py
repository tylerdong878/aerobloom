import threading
import time

import cv2
import numpy as np
import rclpy
from djitellopy import Tello
from geometry_msgs.msg import Twist
from rcl_interfaces.msg import SetParametersResult
from rclpy.callback_groups import MutuallyExclusiveCallbackGroup, ReentrantCallbackGroup
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node
from rclpy.parameter import Parameter
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import CompressedImage, Image
from aerobloom_interfaces.msg import TelloState
from std_msgs.msg import Int32, String

# The Tello streams from one camera at a time. 'downvision 0/1' switches.
#   forward  -- 960x720 colour
#   downward -- 320x240 greyscale, IR sensitive
CAMERAS = {
    "forward": Tello.CAMERA_FORWARD,
    "downward": Tello.CAMERA_DOWNWARD,
}


class CameraFeedPublisher(Node):
    """Puts the Tello video stream onto the ROS graph.

    djitellopy hands a frame over as a numpy array of shape (H, W, 3), dtype
    uint8, in RGB order -- BackgroundFrameRead.update_frame does
    ``np.array(frame.to_image())``, and PIL images are RGB. That maps directly
    onto sensor_msgs/Image with encoding 'rgb8', and onto
    sensor_msgs/CompressedImage once JPEG encoded.

    The downward camera is greyscale, but PyAV still decodes to RGB, so the
    shape and encoding are the same either way -- only the content is grey.
    """

    def __init__(self):
        ## Node name
        super().__init__("camera_feed_publisher")

        # Parameters, so the launch file can retune without editing code
        self.declare_parameter("camera", "forward")
        self.declare_parameter("forward_frame_id", "tello_camera_forward")
        self.declare_parameter("downward_frame_id", "tello_camera_downward")
        self.declare_parameter("fps", 30.0)
        self.declare_parameter("jpeg_quality", 80)
        self.declare_parameter("publish_raw", False)

        camera = self.get_parameter("camera").value
        if camera not in CAMERAS:
            raise ValueError(
                f"camera must be one of {sorted(CAMERAS)}, got {camera!r}")

        # The two cameras sit in different places and have different
        # intrinsics, so they get different frames. tf2 and any calibration
        # will need to tell them apart.
        self.forward_frame_id_ = self.get_parameter("forward_frame_id").value
        self.downward_frame_id_ = self.get_parameter("downward_frame_id").value

        fps = self.get_parameter("fps").value
        self.jpeg_quality_ = self.get_parameter("jpeg_quality").value
        publish_raw = self.get_parameter("publish_raw").value

        # Create Publishers.
        #
        # Sensor-data QoS is best-effort with a shallow queue. The default
        # reliable profile would retransmit dropped frames and grow the queue
        # without bound -- a video frame that arrives late is worthless.
        #
        # Both cameras share one topic, because only one of them streams at a
        # time. Subscribers tell them apart by header.frame_id.
        self.compressed_pub_ = self.create_publisher(
            CompressedImage, "camera/image_raw/compressed", qos_profile_sensor_data)

        # Raw frames are 960*720*3 = ~2 MB each, about 62 MB/s at 30fps, so
        # this stays off unless something downstream genuinely needs pixels
        # (VSLAM will). The dashboard should take the compressed topic.
        self.raw_pub_ = None
        if publish_raw:
            self.raw_pub_ = self.create_publisher(
                Image, "camera/image_raw", qos_profile_sensor_data)

        # Connect to the drone and start the decoder thread
        self.tello_ = self.make_tello()
        self.tello_.connect()
        self.get_logger().info(
            f"Tello connected, battery {self.tello_.get_battery()}%")
        self.tello_.streamon()
        self.reader_ = self.tello_.get_frame_read()

        self.camera_ = None
        self.frame_id_ = self.forward_frame_id_
        self.last_shape_ = None
        # The Tello always starts on the forward camera, and non-EDU Tellos
        # reject 'downvision' entirely, so only send it to switch away
        if camera == "forward":
            self.camera_ = "forward"
        else:
            self.select_camera(camera)

        # Registered after the first switch so startup is not applied twice.
        # This is what makes `ros2 param set ... camera downward` work.
        self.add_on_set_parameters_callback(self.on_set_parameters)

        # get_frame_read() returns a black 300x400 placeholder until the
        # decoder produces a real frame. Holding onto it lets the identity
        # check in the callback skip it: update_frame assigns a brand new
        # array per decoded frame, so `is` distinguishes fresh from stale.
        self.last_frame_ = self.reader_.frame

        # Callback Config
        self.timer_period = 1.0 / fps #seconds
        # Own group so a camera switch (a parameter callback, which can block for
        # seconds waiting on the drone) doesn't freeze the video
        self.timer = self.create_timer(
            self.timer_period, self.timer_callback,
            callback_group=MutuallyExclusiveCallbackGroup())
        self.get_logger().info(f"Publishing Tello video at up to {fps:.0f} fps")

        # Teleop commands from keyboard_teleop. They're carried out here because
        # only one process can bind the Tello's UDP ports.
        #
        # Reentrant group on a MultiThreadedExecutor so a takeoff that blocks
        # for seconds doesn't freeze the video, and an emergency isn't stuck
        # waiting behind it. busy_ serializes the blocking commands.
        self.declare_parameter("cmd_vel_timeout", 0.5)
        self.cmd_vel_timeout_ = self.get_parameter("cmd_vel_timeout").value
        # Stream video and state as usual but only log takeoff, land and sticks, so what
        # the inspector or navigator would do can be watched with the drone held by hand.
        # Reports ToF >= 1 m after a logged takeoff so the nodes believe it is flying.
        self.declare_parameter("dry_run", False)
        self.dry_run_ = self.get_parameter("dry_run").value
        if self.dry_run_:
            self.get_logger().warn("DRY RUN: takeoff, land and sticks are only logged")
        self.busy_ = threading.Lock()
        self.flying_ = False
        self.last_cmd_vel_ = None

        commands = ReentrantCallbackGroup()
        self.create_subscription(
            String, "tello/command", self.command_callback, 10, callback_group=commands)
        self.create_subscription(
            Twist, "cmd_vel", self.cmd_vel_callback, 10, callback_group=commands)
        self.battery_pub_ = self.create_publisher(Int32, "tello/battery", 10)
        self.create_timer(1.0, self.battery_callback)
        self.state_pub_ = self.create_publisher(TelloState, "tello/state", 10)
        self.create_timer(0.1, self.state_callback)
        self.create_timer(0.1, self.watchdog_callback)


    def make_tello(self):
        """The drone to fly; aerobloom_sim's sim_drone returns the simulator instead."""
        return Tello()

    def select_camera(self, camera: str):
        """Point the video stream at one of the two cameras.

        Sends 'downvision' and waits for the drone to acknowledge, so this
        blocks for a moment. The H.264 stream changes resolution, and the
        decoder usually drops a frame or two across the switch.
        """
        self.tello_.set_video_direction(CAMERAS[camera])
        self.camera_ = camera
        self.frame_id_ = (self.forward_frame_id_ if camera == "forward"
                          else self.downward_frame_id_)
        self.last_shape_ = None    # re-log the resolution after the switch
        self.get_logger().info(
            f"Streaming from the {camera} camera (frame_id {self.frame_id_})")


    def on_set_parameters(self, params):
        """Handle `ros2 param set /camera_feed_publisher camera downward`."""
        for param in params:
            if param.name != "camera":
                continue
            if param.value not in CAMERAS:
                return SetParametersResult(
                    successful=False,
                    reason=f"camera must be one of {sorted(CAMERAS)}")
            if param.value == self.camera_:
                continue
            try:
                self.select_camera(param.value)
            except Exception as exc:
                # Rejecting here leaves the parameter at its old value, which
                # is honest: the drone did not switch.
                return SetParametersResult(
                    successful=False, reason=f"switch failed: {exc}")
        return SetParametersResult(successful=True)


    def timer_callback(self):
        frame = self.reader_.frame

        # None is only reachable via get_frame_read(with_queue=True), where
        # the getter pops an empty deque. Skipping a repeat of the previous
        # frame avoids republishing when the timer outruns the decoder.
        if frame is None or frame is self.last_frame_:
            return
        self.last_frame_ = frame

        # Confirms a camera switch actually took effect downstream
        if frame.shape != self.last_shape_:
            self.last_shape_ = frame.shape
            self.get_logger().info(
                f"{self.camera_} camera frame size "
                f"{frame.shape[1]}x{frame.shape[0]}")

        # One timestamp for both topics so they stay correlated
        stamp = self.get_clock().now().to_msg()

        # cv2.imencode assumes its input is BGR, so RGB has to be flipped or
        # the JPEG comes out with red and blue swapped. This is why the sample
        # script's cvtColor is still needed here -- though for a different
        # reason than it was there (cv2.imshow also wants BGR).
        bgr = cv2.cvtColor(frame, cv2.COLOR_RGB2BGR)
        ok, jpeg = cv2.imencode(
            ".jpg", bgr, [int(cv2.IMWRITE_JPEG_QUALITY), self.jpeg_quality_])
        if not ok:
            self.get_logger().warn("JPEG encode failed, dropping frame")
            return

        msg = CompressedImage()
        msg.header.stamp = stamp
        msg.header.frame_id = self.frame_id_
        msg.format = "jpeg"
        msg.data = jpeg.tobytes()

        self.compressed_pub_.publish(msg)

        if self.raw_pub_ is not None:
            self.raw_pub_.publish(self.to_image_msg(frame, stamp))


    def to_image_msg(self, frame: np.ndarray, stamp) -> Image:
        """Map the RGB array onto sensor_msgs/Image, field by field.

        cv_bridge does this too, but it is a compiled dependency whose real
        value is handling encodings we do not have. Six fields is cheaper
        than the apt package.
        """
        height, width, channels = frame.shape

        msg = Image()
        msg.header.stamp = stamp
        msg.header.frame_id = self.frame_id_
        msg.height = height
        msg.width = width
        msg.encoding = "rgb8"
        msg.is_bigendian = 0
        msg.step = width * channels    # bytes per row
        msg.data = frame.tobytes()
        return msg


    def command_callback(self, msg):
        command = msg.data
        if command == "emergency":
            # Fire-and-forget, so it goes out even while a takeoff is blocking
            self.tello_.emergency()
            self.flying_ = False
            self.get_logger().warn("EMERGENCY motor stop")
            return

        if self.dry_run_ and command in ("takeoff", "land"):
            self.get_logger().info(f"[dry run] {command}")
            self.flying_ = command == "takeoff"
            return

        with self.busy_:
            self.get_logger().info(f"command: {command}")
            try:
                if command == "takeoff":
                    # Set first: the 'ok' reply often gets lost while streaming
                    # even though the drone took off
                    self.flying_ = True
                    self.tello_.takeoff()
                elif command == "land":
                    self.flying_ = False
                    self.tello_.land()
                elif command == "toggle_camera":
                    # Through the parameter so `ros2 param get ... camera` stays true
                    new = "downward" if self.camera_ == "forward" else "forward"
                    result = self.set_parameters([Parameter("camera", value=new)])[0]
                    if not result.successful:
                        self.get_logger().warn(f"Camera switch failed: {result.reason}")
                else:
                    self.get_logger().warn(f"Unknown command '{command}'")
            except Exception as exc:
                self.get_logger().warn(f"'{command}' reply error: {exc}")


    def cmd_vel_callback(self, msg: Twist):
        self.last_cmd_vel_ = time.monotonic()
        # Sticks are meaningless mid-takeoff/land, and must not queue up behind one
        if not self.flying_ or not self.busy_.acquire(blocking=False):
            return
        if self.dry_run_:
            self.busy_.release()
            self.get_logger().info(f"[dry run] rc {self.to_rc(msg)}", throttle_duration_sec=0.5)
            return
        try:
            self.tello_.send_rc_control(*self.to_rc(msg))
        finally:
            self.busy_.release()


    @staticmethod
    def to_rc(msg: Twist):
        """Twist (ROS axes, -1..1) to Tello rc (-100..100, right and clockwise positive)."""
        def rc(v):
            return max(-100, min(100, round(v * 100)))
        return rc(-msg.linear.y), rc(msg.linear.x), rc(msg.linear.z), rc(-msg.angular.z)


    def watchdog_callback(self):
        # Teleop sends cmd_vel every frame while flying. If that stops (window
        # closed, node crashed) zero the sticks once so the drone hovers instead
        # of flying off on the last command; the Tello auto-lands after 15s of
        # silence on its own.
        if (self.last_cmd_vel_ is not None
                and time.monotonic() - self.last_cmd_vel_ > self.cmd_vel_timeout_):
            self.last_cmd_vel_ = None
            if self.flying_ and not self.dry_run_:
                self.get_logger().warn("cmd_vel stopped, hovering")
                self.tello_.send_rc_control(0, 0, 0, 0)


    def battery_callback(self):
        self.battery_pub_.publish(Int32(data=self.tello_.get_battery()))


    def state_callback(self):
        state = self.tello_.get_current_state()
        if not state:
            return
        msg = TelloState()
        msg.header.stamp = self.get_clock().now().to_msg()
        msg.header.frame_id = "base_link"
        for field in ("pitch", "roll", "yaw", "vgx", "vgy", "vgz", "h", "tof", "bat",
                      "templ", "temph", "time"):
            setattr(msg, field, int(state.get(field, 0)))
        for field in ("agx", "agy", "agz", "baro"):
            setattr(msg, field, float(state.get(field, 0.0)))
        if self.dry_run_ and self.flying_:
            msg.tof = max(msg.tof, 100)
        self.state_pub_.publish(msg)


    def destroy_node(self):
        # Never leave it in the air with nobody controlling it
        if self.flying_ and not self.dry_run_:
            try:
                self.tello_.land()
            except Exception as exc:
                self.get_logger().warn(f"Land on shutdown failed: {exc}")
        if self.camera_ != "forward":
            try:
                self.select_camera("forward")
            except Exception:
                pass
        # Don't leave the drone pushing video at nobody
        try:
            self.tello_.streamoff()
            self.tello_.end()
        except Exception as exc:
            self.get_logger().warn(f"Tello shutdown was not clean: {exc}")
        super().destroy_node()


def main(args=None):
    # Init comm layer
    rclpy.init(args=args)

    # Create the node
    try:
        node = CameraFeedPublisher()
    except Exception as exc:
        # Almost always "you are not on the drone's WiFi". A full traceback
        # buries that, so log the reason and leave.
        rclpy.logging.get_logger("camera_feed_publisher").error(
            f"Could not start: {exc}")
        rclpy.shutdown()
        return

    # Keep the process node running so it can process callbacks.
    # Multi-threaded so teleop commands run alongside the video timer.
    executor = MultiThreadedExecutor()
    executor.add_node(node)
    try:
        executor.spin()
    except KeyboardInterrupt:
        pass
    finally:
        # Clean up and shutdown cleanly when stopped (e.g., Ctrl+C)
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
