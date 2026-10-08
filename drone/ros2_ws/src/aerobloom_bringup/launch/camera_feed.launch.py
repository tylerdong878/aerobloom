"""Bring up the Tello camera feed publisher.

    ros2 launch aerobloom_bringup camera_feed.launch.py
    ros2 launch aerobloom_bringup camera_feed.launch.py publish_raw:=true

Requires being on the Tello's WiFi.
"""

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():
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
            'frame_id': 'tello_camera',
        }],
    )

    return LaunchDescription([
        publish_raw,
        jpeg_quality,
        fps,
        camera_feed_publisher,
    ])
