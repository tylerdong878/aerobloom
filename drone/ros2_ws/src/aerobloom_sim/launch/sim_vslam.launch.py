"""The real VSLAM pipeline (depth network + RTAB-Map) on the sim drone's camera, checked
against where the sim drone really is.

    ros2 launch aerobloom_sim sim_vslam.launch.py                  # map the sim garden
    ros2 run aerobloom_perception export_map sim_vslam             # after stopping it
    ros2 launch aerobloom_sim sim_vslam.launch.py localize:=true   # navigate on that map

Fly it with keyboard_teleop as with the Tello; Publish Point and 2D Goal Pose work as
usual. Mapping records the AprilTags as landmarks, like a map from the iPhone. With
localize:=true it runs navigation.launch.py, as for the Tello: the localizer, the
inspector and the rest (localizer:=false for RTAB-Map alone, start_at:=home to start
localized on the pad). vslam_check compares the pose with the sim's true pose and logs
the error (also on sim/vslam_error/*). The map goes to maps/sim_vslam (map:= to change),
separate from maps/sim_garden, which sim.launch.py writes from the garden itself.
"""

import os
from pathlib import Path

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription
from launch.conditions import IfCondition, UnlessCondition
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution, PythonExpression
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare

# Resolves into src/ because the workspace is built with --symlink-install
HERE = Path(__file__).resolve()
SIM_SRC = HERE.parents[5] / 'sim' / 'src'
CONFIG = HERE.parents[1] / 'config'
MAPS = HERE.parents[3] / 'maps'
# The garden is outdoors: the Outdoor model and a longer depth range
MODEL = 'depth-anything/Depth-Anything-V2-Metric-Outdoor-Small-hf'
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
        DeclareLaunchArgument('localizer', default_value='true'),
        DeclareLaunchArgument('start_at', default_value=''),
        DeclareLaunchArgument('odometry', default_value='camera'),
        DeclareLaunchArgument('odom_error', default_value='1.0',
                              description="How far the sim Tello's speeds and compass err (0: exact)."),
        Node(package='aerobloom_sim', executable='sim_drone', output='screen',
             parameters=[{'publish_tf': PythonExpression(["'", LaunchConfiguration('odometry'), "' == 'truth'"]),
                          'tf_parent': 'odom'}],
             additional_env={**env, 'TELLO_SIM_ODOM_ERROR': LaunchConfiguration('odom_error')}),
        Node(package='aerobloom_sim', executable='vslam_check', output='screen',
             parameters=[{'map_tags_file': PathJoinSubstitution(
                              [str(MAPS), LaunchConfiguration('map'), 'tag_poses.yaml']),
                          'world_tags_file': str(MAPS / 'sim_garden' / 'tag_poses.yaml')}]),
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
                'model': MODEL,
                # The sim's camera looks 5.7 deg down (render_gl.py)
                'camera_pitch': '0.0997',
                'max_depth': '10.0',
                'map': LaunchConfiguration('map'),
                'fresh_map': LaunchConfiguration('fresh_map'),
                'rviz': LaunchConfiguration('rviz'),
                # truth: map with the true poses, like a LiDAR scan from the iPhone
                'odometry': PythonExpression(["'external' if '", LaunchConfiguration('odometry'),
                                              "' == 'truth' else '", LaunchConfiguration('odometry'), "'"]),
                # Tags as landmarks, as the iPhone maps have them
                'rtabmap_extra': '--RGBD/MarkerDetection true --Marker/Dictionary 20 '
                                 '--Marker/Length 0.15 --Marker/MaxRange 3',
            }.items(),
            condition=UnlessCondition(LaunchConfiguration('localize')),
        ),
        IncludeLaunchDescription(
            PythonLaunchDescriptionSource(PathJoinSubstitution(
                [FindPackageShare('aerobloom_bringup'), 'launch', 'navigation.launch.py'])),
            launch_arguments={
                'tello': 'false',
                'camera_info_file': str(CONFIG / 'sim_camera.yaml'),
                'tag_roles_file': str(CONFIG / 'tag_roles.yaml'),
                'model': MODEL,
                # The sim's camera looks 5.7 deg down (render_gl.py)
                'camera_pitch': '0.0997',
                'max_depth': '10.0',
                'map': LaunchConfiguration('map'),
                'rviz': LaunchConfiguration('rviz'),
                'backend': LaunchConfiguration('backend'),
                'localizer': LaunchConfiguration('localizer'),
                'start_at': LaunchConfiguration('start_at'),
                'odometry': LaunchConfiguration('odometry'),
            }.items(),
            condition=IfCondition(LaunchConfiguration('localize')),
        ),
    ])
