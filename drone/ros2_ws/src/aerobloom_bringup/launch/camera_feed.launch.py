"""Bring up the Tello camera feed publisher.

    ros2 launch aerobloom_bringup camera_feed.launch.py
    ros2 launch aerobloom_bringup camera_feed.launch.py camera:=downward
    ros2 launch aerobloom_bringup camera_feed.launch.py publish_raw:=true

Switch cameras while it runs:

    ros2 param set /camera_feed_publisher camera downward

Requires being on the Tello's WiFi.
"""

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():
    camera = DeclareLaunchArgument(
        'camera',
        default_value='forward',
        description="Which camera to stream: 'forward' (960x720 colour) or "
                    "'downward' (320x240 greyscale IR).",
        choices=['forward', 'downward'],
    )

    publish_raw = DeclareLaunchArgument(
        'publish_raw',
        default_value='false',
        description='Also publish uncompressed sensor_msgs/Image (~62 MB/s). '
                    'Leave off unless something needs raw pixels.',
    )

    jpeg_quality = DeclareLaunchArgument(
        'jpeg_quality',
        default_value='80',
        description='JPEG quality, 1-100.',
    )

    fps = DeclareLaunchArgument(
        'fps',
        default_value='30.0',
        description='Publish rate cap. The Tello stream is about 30 fps.',
    )

    camera_feed_publisher = Node(
        package='aerobloom_drone',
        executable='camera_feed_publisher',
        name='camera_feed_publisher',
        output='screen',
        parameters=[{
            'publish_raw': LaunchConfiguration('publish_raw'),
            'jpeg_quality': LaunchConfiguration('jpeg_quality'),
            'fps': LaunchConfiguration('fps'),
            'camera': LaunchConfiguration('camera'),
        }],
    )

    return LaunchDescription([
        camera,
        publish_raw,
        jpeg_quality,
        fps,
        camera_feed_publisher,
    ])
