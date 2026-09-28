"""Bring up the camera feed publisher on its own.

    ros2 launch aerobloom_bringup camera_feed.launch.py
"""

from launch import LaunchDescription
from launch_ros.actions import Node


def generate_launch_description():
    camera_feed_publisher = Node(
        package='aerobloom_drone',
        executable='camera_feed_publisher',
        name='camera_feed_publisher',
        output='screen',
    )

    return LaunchDescription([
        camera_feed_publisher,
    ])
