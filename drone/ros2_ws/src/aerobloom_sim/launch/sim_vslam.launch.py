"""The real VSLAM pipeline (depth network + RTAB-Map) on the sim drone's camera, checked
against where the sim drone really is.

    ros2 launch aerobloom_sim sim_vslam.launch.py                  # map the sim garden
    ros2 launch aerobloom_sim sim_vslam.launch.py localize:=true   # navigate on that map

Fly it with keyboard_teleop as with the Tello; Publish Point and 2D Goal Pose work as
usual. vslam_check compares RTAB-Map's pose with the sim's true pose and logs the error
(also on sim/vslam_error/*). The map goes to maps/sim_vslam (map:= to change), separate
from maps/sim_garden, which sim.launch.py writes from the garden itself.
"""

import os
from pathlib import Path

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription
from launch.conditions import IfCondition
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare

# Resolves into src/ because the workspace is built with --symlink-install
HERE = Path(__file__).resolve()
SIM_SRC = HERE.parents[5] / 'sim' / 'src'
CONFIG = HERE.parents[1] / 'config'
CAMERA = {'TELLO_SIM': 'fpv', 'TELLO_SIM_RES': '960x720', 'TELLO_SIM_FOV': '54.449',
          'TELLO_SIM_HUD': '0'}


def generate_launch_description():
    env = {**CAMERA, 'PYTHONPATH': os.pathsep.join(
        [str(SIM_SRC)] + [p for p in os.environ.get('PYTHONPATH', '').split(os.pathsep) if p])}
    return LaunchDescription([
        DeclareLaunchArgument('map', default_value='sim_vslam'),
        DeclareLaunchArgument('localize', default_value='false',
                              description='Localize on the saved map instead of mapping.'),
        DeclareLaunchArgument('fresh_map', default_value='false'),
        DeclareLaunchArgument('rviz', default_value='true'),
        DeclareLaunchArgument('dashboard', default_value='true'),
        DeclareLaunchArgument('backend', default_value='http://localhost:8000'),
        Node(package='aerobloom_sim', executable='sim_drone', output='screen',
             parameters=[{'publish_tf': False}], additional_env=env),
        Node(package='aerobloom_sim', executable='vslam_check', output='screen'),
        Node(package='aerobloom_bridge', executable='dashboard_bridge', output='screen',
             parameters=[{'backend': LaunchConfiguration('backend'),
                          'tag_roles_file': str(CONFIG / 'tag_roles.yaml')}],
             condition=IfCondition(LaunchConfiguration('dashboard'))),
        IncludeLaunchDescription(
            PythonLaunchDescriptionSource(PathJoinSubstitution(
                [FindPackageShare('aerobloom_bringup'), 'launch', 'vslam.launch.py'])),
            launch_arguments={
                'tello': 'false',
                'camera_info_file': str(CONFIG / 'sim_camera.yaml'),
                # The garden is outdoors: the Outdoor model and a longer depth range
                'model': 'depth-anything/Depth-Anything-V2-Metric-Outdoor-Small-hf',
                'max_depth': '10.0',
                'map': LaunchConfiguration('map'),
                'localize': LaunchConfiguration('localize'),
                'fresh_map': LaunchConfiguration('fresh_map'),
                'rviz': LaunchConfiguration('rviz'),
            }.items(),
        ),
    ])
