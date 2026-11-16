"""Bring up the Tello camera feed publisher, and the bridge that streams it to the dashboard.

    ros2 launch aerobloom_bringup camera_feed.launch.py
    ros2 launch aerobloom_bringup camera_feed.launch.py camera:=downward
    ros2 launch aerobloom_bringup camera_feed.launch.py publish_raw:=true
    ros2 launch aerobloom_bringup camera_feed.launch.py backend:=http://192.168.1.20:8000
    ros2 launch aerobloom_bringup camera_feed.launch.py dashboard:=false
    ros2 launch aerobloom_bringup camera_feed.launch.py dry_run:=true   # only log commands

Switch cameras while it runs:

    ros2 param set /camera_feed_publisher camera downward

Requires being on the Tello's WiFi. The bridge keeps retrying quietly until the
dashboard backend is up, so it's harmless without one.
"""

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.conditions import IfCondition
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

    dashboard = DeclareLaunchArgument(
        'dashboard',
        default_value='true',
        description='Stream the camera and battery to the dashboard backend.',
    )

    backend = DeclareLaunchArgument(
        'backend',
        default_value='http://localhost:8000',
        description='Dashboard backend (app/backend). localhost works when it runs on '
                    'this laptop; the Tello WiFi reaches nothing else.',
    )

    dry_run = DeclareLaunchArgument(
        'dry_run',
        default_value='false',
        description='Only log takeoff, land and sticks instead of flying (drone held by hand).',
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
            'dry_run': LaunchConfiguration('dry_run'),
        }],
    )

    dashboard_bridge = Node(
        package='aerobloom_bridge',
        executable='dashboard_bridge',
        name='dashboard_bridge',
        output='screen',
        parameters=[{'backend': LaunchConfiguration('backend')}],
        condition=IfCondition(LaunchConfiguration('dashboard')),
    )

    return LaunchDescription([
        camera,
        publish_raw,
        jpeg_quality,
        fps,
        dashboard,
        backend,
        dry_run,
        camera_feed_publisher,
        dashboard_bridge,
    ])
