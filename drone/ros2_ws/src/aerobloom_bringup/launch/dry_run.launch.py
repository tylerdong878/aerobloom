"""Try navigation on a saved map's exported files, with a pretend drone. No Tello needed.

    ros2 launch aerobloom_bringup dry_run.launch.py map:=lab

Click Publish Point or 2D Goal Pose in RViz and watch the pretend drone fly it. Waypoints
and photos from a dry run go to /tmp/aerobloom_dry_run, never into the real map folder.

The inspector runs too, without video, on the pretend drone's made-up tag sightings:

    ros2 action send_goal --feedback /inspect_plant \
      aerobloom_interfaces/action/InspectPlant "{plant_id: plant_1}"
"""

from pathlib import Path

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, OpaqueFunction
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare

MAPS_DIR = Path(__file__).resolve().parents[3] / 'maps'


def tags_and_inspector(context):
    # Same map -> tag_<id> frames and inspector as navigation.launch.py
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        'navigation_launch', Path(__file__).resolve().parent / 'navigation.launch.py')
    nav = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(nav)
    name = LaunchConfiguration('map').perform(context)
    folder = Path(LaunchConfiguration('maps_dir').perform(context)) / name
    return nav.tag_frames(folder) + nav.inspection(
        name, '/tmp/aerobloom_dry_run', camera=False, recorder_required=False)


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument('map', default_value='lab'),
        DeclareLaunchArgument('maps_dir', default_value=str(MAPS_DIR)),
        OpaqueFunction(function=tags_and_inspector),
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
        Node(package='aerobloom_navigation', executable='drone_marker'),
        Node(
            package='rviz2',
            executable='rviz2',
            arguments=['-d', PathJoinSubstitution(
                [FindPackageShare('aerobloom_bringup'), 'rviz', 'navigation.rviz'])],
        ),
    ])
