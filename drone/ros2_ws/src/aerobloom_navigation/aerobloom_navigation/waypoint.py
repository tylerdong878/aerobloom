"""Command line for the navigator's waypoints.

    ros2 run aerobloom_navigation waypoint save bed_1
    ros2 run aerobloom_navigation waypoint go bed_1
    ros2 run aerobloom_navigation waypoint list
    ros2 run aerobloom_navigation waypoint route bed_1 bed_2 home
    ros2 run aerobloom_navigation waypoint mission            # fly the route, photo at each
    ros2 run aerobloom_navigation waypoint delete bed_1
"""
import sys

import rclpy
from aerobloom_interfaces.srv import WaypointCommand
from rclpy.utilities import remove_ros_args


def main():
    args = remove_ros_args(sys.argv)[1:]
    if not args:
        sys.exit(__doc__)
    rclpy.init()
    node = rclpy.create_node("waypoint_cli")
    client = node.create_client(WaypointCommand, "nav/waypoint")
    if not client.wait_for_service(timeout_sec=5.0):
        sys.exit("navigator is not running (start vslam.launch.py or navigation.launch.py)")
    future = client.call_async(WaypointCommand.Request(command=" ".join(args)))
    rclpy.spin_until_future_complete(node, future, timeout_sec=30.0)
    res = future.result()
    node.destroy_node()
    rclpy.shutdown()
    if res is None:
        sys.exit("navigator did not answer")
    print(res.message)
    sys.exit(0 if res.success else 1)


if __name__ == "__main__":
    main()
