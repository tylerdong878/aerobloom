import cv2
import numpy as np
import rclpy
from djitellopy import Tello
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import CompressedImage, Image


class CameraFeedPublisher(Node):
    """Puts the Tello video stream onto the ROS graph.

    djitellopy hands a frame over as a numpy array of shape (H, W, 3), dtype
    uint8, in RGB order -- BackgroundFrameRead.update_frame does
    ``np.array(frame.to_image())``, and PIL images are RGB. That maps directly
    onto sensor_msgs/Image with encoding 'rgb8', and onto
    sensor_msgs/CompressedImage once JPEG encoded.
    """

    def __init__(self):
        ## Node name
        super().__init__("camera_feed_publisher")

        # Parameters, so the launch file can retune without editing code
        self.declare_parameter("frame_id", "tello_camera")
        self.declare_parameter("fps", 30.0)
        self.declare_parameter("jpeg_quality", 80)
        self.declare_parameter("publish_raw", False)

        self.frame_id_ = self.get_parameter("frame_id").value
        fps = self.get_parameter("fps").value
        self.jpeg_quality_ = self.get_parameter("jpeg_quality").value
        publish_raw = self.get_parameter("publish_raw").value

        # Create Publishers.
        #
        # Sensor-data QoS is best-effort with a shallow queue. The default
        # reliable profile would retransmit dropped frames and grow the queue
        # without bound -- a video frame that arrives late is worthless.
        self.compressed_pub_ = self.create_publisher(
            CompressedImage, "camera/image_raw/compressed", qos_profile_sensor_data)

        # Raw frames are 960*720*3 = ~2 MB each, about 62 MB/s at 30fps
        # The dashboard should take the compressed topic.
        self.raw_pub_ = None
        if publish_raw:
            self.raw_pub_ = self.create_publisher(
                Image, "camera/image_raw", qos_profile_sensor_data)

        # Connect to the drone and start the decoder thread
        self.tello_ = Tello()
        self.tello_.connect()
        self.get_logger().info(
            f"Tello connected, battery {self.tello_.get_battery()}%")
        self.tello_.streamon()
        self.reader_ = self.tello_.get_frame_read()

        # get_frame_read() returns a black 300x400 placeholder until the
        # decoder produces a real frame. Holding onto it lets the identity
        # check in the callback skip it: update_frame assigns a brand new
        # array per decoded frame, so `is` distinguishes fresh from stale.
        self.last_frame_ = self.reader_.frame

        # Callback Config
        self.timer_period = 1.0 / fps #seconds
        self.timer = self.create_timer(self.timer_period, self.timer_callback)
        self.get_logger().info(f"Publishing Tello video at up to {fps:.0f} fps")


    def timer_callback(self):
        frame = self.reader_.frame

        # Skipps previous frames
        if frame is None or frame is self.last_frame_:
            return
        self.last_frame_ = frame

        # One timestamp for both topics so they stay correlated
        stamp = self.get_clock().now().to_msg()

        # cv2.imencode assumes its input is BGR, so RGB has to be flipped or
        # the JPEG comes out with red and blue swapped.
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


    def destroy_node(self):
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

    # Keep the process node running so it can process callbacks
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        # Clean up and shutdown cleanly when stopped (e.g., Ctrl+C)
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
