"""Try navigation on a saved map's exported files, with a pretend drone. No Tello needed.

    ros2 launch aerobloom_bringup dry_run.launch.py map:=lab

Click Publish Point or 2D Goal Pose in RViz and watch the pretend drone fly it. Waypoints
and photos from a dry run go to /tmp/aerobloom_dry_run, never into the real map folder.
"""

from pathlib import Path

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare

MAPS_DIR = Path(__file__).resolve().parents[3] / 'maps'


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument('map', default_value='lab'),
        DeclareLaunchArgument('maps_dir', default_value=str(MAPS_DIR)),
        Node(
            package='aerobloom_navigation',
            executable='dry_run',
            output='screen',
            parameters=[{'map': LaunchConfiguration('map'),
                         'maps_dir': LaunchConfiguration('maps_dir')}],
        ),
        Node(
            package='aerobloom_navigation',
            executable='navigator',
            output='screen',
            parameters=[{'map_name': LaunchConfiguration('map'),
                         'maps_dir': '/tmp/aerobloom_dry_run'}],
        ),
        Node(
            package='rviz2',
            executable='rviz2',
            arguments=['-d', PathJoinSubstitution(
                [FindPackageShare('aerobloom_bringup'), 'rviz', 'vslam.rviz'])],
        ),
    ])
