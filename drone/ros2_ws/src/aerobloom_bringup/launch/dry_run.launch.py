"""Try navigation on a saved map's exported files, with a pretend drone. No Tello needed.

    ros2 launch aerobloom_bringup dry_run.launch.py map:=lab

Click Publish Point or 2D Goal Pose in RViz and watch the pretend drone fly it. Waypoints
and photos from a dry run go to /tmp/aerobloom_dry_run, never into the real map folder.
"""

from pathlib import Path

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, OpaqueFunction
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare

MAPS_DIR = Path(__file__).resolve().parents[3] / 'maps'


def tags(context):
    # Same map -> tag_<id> frames as navigation.launch.py
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        'navigation_launch', Path(__file__).resolve().parent / 'navigation.launch.py')
    nav = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(nav)
    folder = Path(LaunchConfiguration('maps_dir').perform(context)) / \
        LaunchConfiguration('map').perform(context)
    return nav.tag_frames(folder)


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument('map', default_value='lab'),
        DeclareLaunchArgument('maps_dir', default_value=str(MAPS_DIR)),
        OpaqueFunction(function=tags),
        Node(
            package='aerobloom_navigation',
            executable='dry_run',
            output='screen',
            parameters=[{'map': LaunchConfiguration('map'),
                         'maps_dir': LaunchConfiguration('maps_dir'),
                         'topic_prefix': '/map_static'}],
        ),
        Node(
            package='aerobloom_navigation',
            executable='navigator',
            output='screen',
            parameters=[{'map_name': LaunchConfiguration('map'),
                         'maps_dir': '/tmp/aerobloom_dry_run',
                         'map_topic': '/map_static/octomap_occupied_space',
                         'free_topic': '/map_static/octomap_empty_space'}],
        ),
        Node(
            package='rviz2',
            executable='rviz2',
            arguments=['-d', PathJoinSubstitution(
                [FindPackageShare('aerobloom_bringup'), 'rviz', 'navigation.rviz'])],
        ),
    ])
