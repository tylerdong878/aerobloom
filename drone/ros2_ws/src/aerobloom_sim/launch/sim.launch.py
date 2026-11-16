"""The whole drone stack on the simulator: no Tello, no VSLAM.

    ros2 launch aerobloom_sim sim.launch.py
    ros2 action send_goal --feedback /inspect_plant \
      aerobloom_interfaces/action/InspectPlant "{plant_id: plant_1}"

The sim garden is exported as a map (maps/sim_garden) on every launch, and the sim drone
publishes its true pose as map -> base_link where RTAB-Map would. Everything else is the
real thing: tag_detector on the rendered camera, navigator, inspector, video_recorder,
video_uploader, and the dashboard bridge. Fly by hand with keyboard_teleop as usual.
"""

import importlib.util
import os
import sys
from pathlib import Path

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, OpaqueFunction
from launch.conditions import IfCondition
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare

# Resolves into src/ because the workspace is built with --symlink-install
HERE = Path(__file__).resolve()
MAPS_DIR = HERE.parents[3] / 'maps'
SIM_SRC = HERE.parents[5] / 'sim' / 'src'
CONFIG = HERE.parents[1] / 'config'
CAMERA = {'TELLO_SIM': 'fpv', 'TELLO_SIM_RES': '960x720', 'TELLO_SIM_FOV': '54.449',
          'TELLO_SIM_HUD': '0'}


def bringup_launch(name):
    path = Path(FindPackageShare('aerobloom_bringup').find('aerobloom_bringup')) / 'launch' / name
    spec = importlib.util.spec_from_file_location(name.split('.')[0], path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def sim_stack(context):
    name = LaunchConfiguration('map').perform(context)
    maps_dir = Path(LaunchConfiguration('maps_dir').perform(context))
    backend = LaunchConfiguration('backend').perform(context)

    sys.path.insert(0, str(SIM_SRC))
    from sim import export_map
    export_map.export(maps_dir / name)

    env = {**CAMERA, 'PYTHONPATH': os.pathsep.join(
        [str(SIM_SRC)] + [p for p in os.environ.get('PYTHONPATH', '').split(os.pathsep) if p])}
    roles = str(CONFIG / 'tag_roles.yaml')
    inspection_yaml = Path(FindPackageShare('aerobloom_bringup').find('aerobloom_bringup')) \
        / 'config' / 'inspection.yaml'
    maps = {'map_topic': '/map_static/octomap_occupied_space',
            'free_topic': '/map_static/octomap_empty_space'}

    return bringup_launch('navigation.launch.py').tag_frames(maps_dir / name) + [
        Node(package='aerobloom_sim', executable='sim_drone', output='screen',
             additional_env=env),
        Node(package='aerobloom_navigation', executable='map_publisher', output='screen',
             parameters=[{'map': name, 'maps_dir': str(maps_dir)}]),
        Node(package='aerobloom_navigation', executable='navigator', output='screen',
             parameters=[{'map_name': name, 'maps_dir': str(maps_dir), **maps}]),
        Node(package='aerobloom_navigation', executable='inspector', output='screen',
             parameters=[str(inspection_yaml),
                         {'map_name': name, 'maps_dir': str(maps_dir), 'tag_roles_file': roles,
                          'map_topic': maps['map_topic']}]),
        Node(package='aerobloom_perception', executable='tag_detector', output='screen',
             parameters=[{'camera_info_file': str(CONFIG / 'sim_camera.yaml')}]),
        Node(package='aerobloom_drone', executable='video_recorder', output='screen'),
        Node(package='aerobloom_bridge', executable='video_uploader', output='screen',
             parameters=[{'backend': backend, 'tag_roles_file': roles}]),
        Node(package='aerobloom_bridge', executable='dashboard_bridge', output='screen',
             parameters=[{'backend': backend}],
             condition=IfCondition(LaunchConfiguration('dashboard'))),
    ]


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument('map', default_value='sim_garden',
                              description='Map folder the sim garden is exported to.'),
        DeclareLaunchArgument('maps_dir', default_value=str(MAPS_DIR)),
        DeclareLaunchArgument('backend', default_value='http://localhost:8000',
                              description='Dashboard backend for the live camera and photos.'),
        DeclareLaunchArgument('dashboard', default_value='true',
                              description='Stream the sim camera and battery to the dashboard.'),
        DeclareLaunchArgument('rviz', default_value='true'),
        OpaqueFunction(function=sim_stack),
        Node(package='rviz2', executable='rviz2',
             arguments=['-d', PathJoinSubstitution(
                 [FindPackageShare('aerobloom_bringup'), 'rviz', 'navigation.rviz'])],
             condition=IfCondition(LaunchConfiguration('rviz'))),
    ])
