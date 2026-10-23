"""Navigate on a saved map. Nothing is mapped: RTAB-Map only localizes on it.

    ros2 launch aerobloom_bringup navigation.launch.py map:=lab

Runs the same camera, depth and RTAB-Map pipeline as vslam.launch.py (that is how the
drone knows where it is), with RTAB-Map in localization mode so the map stays as it was.
Take off facing something you mapped, wait for the drone to appear on the map in RViz,
then set goals with 2D Goal Pose.
"""

from pathlib import Path

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription, OpaqueFunction
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from launch_ros.substitutions import FindPackageShare

# Resolves into src/ because the workspace is built with --symlink-install
MAPS_DIR = Path(__file__).resolve().parents[3] / 'maps'


def include_vslam(context):
    name = LaunchConfiguration('map').perform(context)
    maps_dir = Path(LaunchConfiguration('maps_dir').perform(context))
    if not (maps_dir / name / 'rtabmap.db').exists():
        found = sorted(p.parent.name for p in maps_dir.glob('*/rtabmap.db'))
        raise RuntimeError(
            f"No map '{name}' in {maps_dir}. Saved maps: {', '.join(found) or 'none'}")

    vslam = Path(FindPackageShare('aerobloom_bringup').perform(context)) / 'launch' / 'vslam.launch.py'
    return [IncludeLaunchDescription(
        PythonLaunchDescriptionSource(str(vslam)),
        launch_arguments={
            'map': name,
            'maps_dir': str(maps_dir),
            'localize': 'true',
            'fresh_map': 'false',
            'nav': 'true',
            'model': LaunchConfiguration('model').perform(context),
        }.items(),
    )]


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument('map', description='Saved map to navigate on (a folder under maps_dir).'),
        DeclareLaunchArgument('maps_dir', default_value=str(MAPS_DIR)),
        DeclareLaunchArgument(
            'model', default_value='depth-anything/Depth-Anything-V2-Metric-Indoor-Small-hf',
            description='Use the same depth model the map was built with.'),
        OpaqueFunction(function=include_vslam),
    ])
