"""Monocular VSLAM: Tello camera -> metric depth network -> RTAB-Map, viewed in RViz.

    ros2 launch aerobloom_bringup vslam.launch.py
    ros2 launch aerobloom_bringup vslam.launch.py model:=depth-anything/Depth-Anything-V2-Metric-Outdoor-Small-hf
    ros2 launch aerobloom_bringup vslam.launch.py map:=greenhouse          # continue a named map
    ros2 launch aerobloom_bringup vslam.launch.py tello:=false   # camera from elsewhere

Fly it with keyboard_teleop in another shell. The map database goes to
drone/ros2_ws/maps/<map>/rtabmap.db; relaunching with the same name continues
it unless fresh_map:=true. Export it for navigation with export_map afterwards.
Set goals with RViz's 2D Goal Pose; the navigator plans in 3D and flies there.
"""

from pathlib import Path

from launch import LaunchDescription
from launch.actions import (DeclareLaunchArgument, GroupAction, IncludeLaunchDescription,
                            OpaqueFunction)
from launch.conditions import IfCondition
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution, PythonExpression
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare


# Resolves into src/ because the workspace is built with --symlink-install
MAPS_DIR = Path(__file__).resolve().parents[3] / 'maps'


def make_map_dir(context):
    maps_dir = LaunchConfiguration('maps_dir').perform(context)
    (Path(maps_dir) / LaunchConfiguration('map').perform(context)).mkdir(parents=True, exist_ok=True)
    return []


def generate_launch_description():
    bringup = FindPackageShare('aerobloom_bringup')

    args = [
        DeclareLaunchArgument(
            'model',
            default_value='depth-anything/Depth-Anything-V2-Metric-Indoor-Small-hf',
            description='Hugging Face depth model. Indoor (max 20 m) or Outdoor (max 80 m) variant.'),
        DeclareLaunchArgument(
            'max_depth', default_value='6.0',
            description='Depth beyond this (m) is marked invalid; far predictions are the least reliable.'),
        DeclareLaunchArgument(
            'output_scale', default_value='0.5',
            description='RGB-D size relative to the camera frame (0.5 = 480x360).'),
        DeclareLaunchArgument('tello', default_value='true',
                              description='Start the Tello camera node.'),
        DeclareLaunchArgument(
            'camera_info_file',
            default_value=PathJoinSubstitution([bringup, 'config', 'tello_camera.yaml']),
            description='Calibration of the camera the depth network runs on.'),
        DeclareLaunchArgument('rviz', default_value='true'),
        DeclareLaunchArgument('rtabmap_viz', default_value='false',
                              description="RTAB-Map's own GUI, useful for loop closures."),
        DeclareLaunchArgument('map', default_value='scratch',
                              description='Map name, a folder under maps_dir.'),
        DeclareLaunchArgument('maps_dir', default_value=str(MAPS_DIR)),
        DeclareLaunchArgument('fresh_map', default_value='false',
                              description='Delete this map and start over.'),
        DeclareLaunchArgument('localize', default_value='false',
                              description='Localize on the saved map without changing it.'),
        DeclareLaunchArgument('rtabmap_extra', default_value='',
                              description='Extra RTAB-Map arguments, e.g. "--Vis/FeatureType 6".'),
        DeclareLaunchArgument('map_topics', default_value='/rtabmap',
                              description='Where the navigator reads the map voxels from.'),
        DeclareLaunchArgument('rviz_config', default_value='vslam.rviz'),
        DeclareLaunchArgument('nav', default_value='true',
                              description='Start the navigator (idle until it gets a goal).'),
        DeclareLaunchArgument('takeoff_height', default_value='0.0',
                              description='m above the floor the drone takes off from (a dock on a table).'),
        DeclareLaunchArgument(
            'odometry', default_value='camera',
            description="camera: RTAB-Map's visual odometry on the camera and predicted depth; "
                        "tello: the Tello's own speeds, compass and height (tello_odometry); "
                        "external: odom -> base_link from elsewhere (the sim's true pose)."),
        DeclareLaunchArgument('camera_pitch', default_value='0.0',
                              description='How far the camera points down, rad.'),
        DeclareLaunchArgument('publish_tf_map', default_value='true',
                              description='RTAB-Map publishes map -> odom (false: the localizer does).'),
    ]

    camera = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            PathJoinSubstitution([bringup, 'launch', 'camera_feed.launch.py'])),
        condition=IfCondition(LaunchConfiguration('tello')),
    )

    # Camera optical frame (z forward, x right, y down) relative to the body
    # (x forward, y left, z up), a few cm ahead of centre
    camera_tf = Node(
        package='tf2_ros',
        executable='static_transform_publisher',
        arguments=['--x', '0.05', '--roll', PythonExpression(['-1.5708 - ', LaunchConfiguration('camera_pitch')]),
                   '--yaw', '-1.5708',
                   '--frame-id', 'base_link', '--child-frame-id', 'tello_camera_forward'],
    )

    depth = Node(
        package='aerobloom_perception',
        executable='depth_estimator',
        output='screen',
        parameters=[{
            'model': LaunchConfiguration('model'),
            'max_depth': LaunchConfiguration('max_depth'),
            'output_scale': LaunchConfiguration('output_scale'),
            'camera_info_file': LaunchConfiguration('camera_info_file'),
        }],
    )

    rtabmap = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            PathJoinSubstitution([FindPackageShare('rtabmap_launch'), 'launch', 'rtabmap.launch.py'])),
        launch_arguments={
            'rgb_topic': '/vslam/rgb/image',
            'depth_topic': '/vslam/depth/image',
            'camera_info_topic': '/vslam/rgb/camera_info',
            'frame_id': 'base_link',
            'database_path': PathJoinSubstitution(
                [LaunchConfiguration('maps_dir'), LaunchConfiguration('map'), 'rtabmap.db']),
            # All three come from one callback with one header
            'approx_sync': 'false',
            'localization': LaunchConfiguration('localize'),
            # Never wipe a map we were asked to localize on
            # Ray tracing marks the space the camera saw through as free, so the
            # planner can tell it from space it never saw
            'args': PythonExpression(
                ["('-d ' if '", LaunchConfiguration('fresh_map'), "' == 'true' and '",
                 LaunchConfiguration('localize'), "' != 'true' else '')"
                 " + '--Grid/RayTracing true ", LaunchConfiguration('rtabmap_extra'), "'"]),
            # Mono depth is noisy, so odometry gets lost; start a new segment
            # straight away and let loop closure stitch it back into the map
            'odom_args': '--Odom/ResetCountdown 1',
            'visual_odometry': PythonExpression(
                ["'true' if '", LaunchConfiguration('odometry'), "' == 'camera' else 'false'"]),
            'odom_frame_id': PythonExpression(
                ["'' if '", LaunchConfiguration('odometry'), "' == 'camera' else 'odom'"]),
            'publish_tf_map': LaunchConfiguration('publish_tf_map'),
            'rtabmap_viz': LaunchConfiguration('rtabmap_viz'),
            'rviz': 'false',
        }.items(),
    )

    # odom -> base_link from the Tello's speeds, compass and height, instead of the camera
    tello_odom = Node(
        package='aerobloom_drone', executable='tello_odometry',
        parameters=[{'publish_tf': True, 'odom_frame': 'odom'}],
        condition=IfCondition(PythonExpression(["'", LaunchConfiguration('odometry'), "' == 'tello'"])),
    )

    drone_marker = Node(package='aerobloom_navigation', executable='drone_marker')

    navigator = Node(
        package='aerobloom_navigation',
        executable='navigator',
        output='screen',
        parameters=[{
            'map_name': LaunchConfiguration('map'),
            'maps_dir': LaunchConfiguration('maps_dir'),
            'map_topic': [LaunchConfiguration('map_topics'), '/octomap_occupied_space'],
            'free_topic': [LaunchConfiguration('map_topics'), '/octomap_empty_space'],
            # Always a float, so takeoff_height:=1 doesn't clash with the double parameter
            'takeoff_height': PythonExpression(
                ['float(', LaunchConfiguration('takeoff_height'), ')']),
        }],
        condition=IfCondition(LaunchConfiguration('nav')),
    )

    # Included launch files leak their arguments into ours; without the scope, the
    # rviz:=false passed to rtabmap.launch.py would also switch our RViz off
    rtabmap = GroupAction([rtabmap], scoped=True)

    rviz = Node(
        package='rviz2',
        executable='rviz2',
        arguments=['-d', PathJoinSubstitution([bringup, 'rviz', LaunchConfiguration('rviz_config')])],
        condition=IfCondition(LaunchConfiguration('rviz')),
    )

    return LaunchDescription(
        args + [OpaqueFunction(function=make_map_dir), camera, camera_tf, depth, tello_odom,
                rtabmap, navigator, drone_marker, rviz])
