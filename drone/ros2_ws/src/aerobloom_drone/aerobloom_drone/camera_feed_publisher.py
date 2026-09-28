import rclpy
from rclpy.node import Node
from std_msgs.msg import String


class CameraFeedPublisher(Node):
    def __init__(self):
        ## Node name
        super().__init__("camera_feed_publisher")

        ##Log message to console
        self.get_logger().info("Hello, ROS 2 Node has been started!")

        # Create Publisher
        self.publisher_ = self.create_publisher(String, "camera_feed_publisher", 10)

        # Count of messages published so far
        self.counter_ = 0

        # Callback Config
        self.timer_period = 0.2 #seconds
        self.timer = self.create_timer(self.timer_period, self.timer_callback)


    def timer_callback(self):
        msg = String()
        msg.data = f"node for camera feed count: {self.counter_}"

        # Pub the message and log to console
        self.publisher_.publish(msg)
        self.get_logger().info(f'Publishing: {msg.data}')

        self.counter_ += 1


def main(args=None):
    # Init comm layer
    rclpy.init(args=args)

    # Create the node
    node = CameraFeedPublisher()

    # Keep the process node running so it can process callbacks
    rclpy.spin(node)

    # Clean up and shutdown cleanly when stopped (e.g., Ctrl+C)
    rclpy.shutdown()


if __name__ == '__main__':
    main()
