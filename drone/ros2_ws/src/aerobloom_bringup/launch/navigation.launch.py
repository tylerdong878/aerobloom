"""Navigate on a saved map. Nothing is mapped: RTAB-Map only localizes on it.

    ros2 launch aerobloom_bringup navigation.launch.py map:=lab

Runs the same camera, depth and RTAB-Map pipeline as vslam.launch.py (that is how the
drone knows where it is), with RTAB-Map in localization mode so the map stays as it was.
Take off facing something you mapped, wait for the drone to appear on the map in RViz,
then set goals with 2D Goal Pose. Also runs plant inspection: tag_detector, the
inspector, video_recorder, and video_uploader, which sends the photos to the dashboard
backend (backend:=, default http://localhost:8000):

    ros2 action send_goal --feedback /inspect_plant \
      aerobloom_interfaces/action/InspectPlant "{plant_id: plant_1}"
"""

import sqlite3
from pathlib import Path

import yaml

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription, OpaqueFunction
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare

# Resolves into src/ because the workspace is built with --symlink-install
MAPS_DIR = Path(__file__).resolve().parents[3] / 'maps'
CONFIG = Path(__file__).resolve().parents[1] / 'config'

# Localizing needs the same features the map was built with. Drone maps and maps from
# the RTAB-Map iPhone app differ (ORB vs BRIEF), so take them from the database, along
# with the AprilTag settings when the map has tag landmarks.
MAP_PARAMS = ('Kp/DetectorStrategy', 'Vis/FeatureType', 'BRIEF/Bytes', 'GFTT/QualityLevel',
              'Kp/MaxFeatures', 'Vis/MaxFeatures',
              'RGBD/MarkerDetection', 'Marker/Dictionary', 'Marker/Length')


def feature_args(db):
    con = sqlite3.connect(f'file:{db}?mode=ro', uri=True)
    row = con.execute("SELECT parameters FROM Info WHERE parameters IS NOT NULL "
                      "AND length(parameters) > 0 ORDER BY time_enter DESC LIMIT 1").fetchone()
    con.close()
    stored = dict(p.split(':', 1) for p in (row[0] if row else '').split(';') if ':' in p)
    # Our tags (AprilTag 36h11 = OpenCV dictionary 20, 0.15 m) when the map doesn't say.
    # Marker/Length <= 0 would size each tag from depth, which here is only predicted;
    # with the real size the tag's pose comes from its corners alone
    stored.setdefault('Marker/Dictionary', '20')
    if float(stored.get('Marker/Length') or 0) <= 0:
        stored['Marker/Length'] = '0.15'
    return ' '.join(f'--{k} {stored[k]}' for k in MAP_PARAMS if k in stored)


def tag_frames(folder):
    """A static map -> tag_<id> frame for each tag in the map's tag_poses.yaml."""
    path = folder / 'tag_poses.yaml'
    if not path.exists():
        return []
    tags = (yaml.safe_load(path.read_text()) or {}).get('tags') or {}
    nodes = []
    for tid, pose in tags.items():
        (x, y, z), (qx, qy, qz, qw) = pose['position'], pose['orientation']
        nodes.append(Node(
            package='tf2_ros', executable='static_transform_publisher',
            name=f'tag_{tid}_frame',
            arguments=['--x', str(x), '--y', str(y), '--z', str(z), '--qx', str(qx),
                       '--qy', str(qy), '--qz', str(qz), '--qw', str(qw),
                       '--frame-id', 'map', '--child-frame-id', f'tag_{tid}']))
    return nodes


def include_vslam(context):
    name = LaunchConfiguration('map').perform(context)
    maps_dir = Path(LaunchConfiguration('maps_dir').perform(context))
    if not (maps_dir / name / 'rtabmap.db').exists():
        found = sorted(p.parent.name for p in maps_dir.glob('*/rtabmap.db'))
        raise RuntimeError(
            f"No map '{name}' in {maps_dir}. Saved maps: {', '.join(found) or 'none'}")

    # Overrides for settings maps from the iPhone app bring along:
    # - Mem/GenerateIds=false: live ROS frames have no ids, so every frame would be dropped
    # - RGBD/OptimizeFromGraphEnd=true: moves the whole map on each localization and rebuilds
    #   it (10+ s); localizing should move the drone on a fixed map instead
    # - Vis/MinInliers=20: RTAB-Map's default, whatever the map was made with
    # - Marker/MaxRange=3: a 0.15 m tag further than 3 m is under ~50 px on the Tello, too
    #   few for a reliable orientation, and one bad tag pose moves the whole localization
    extra = feature_args(maps_dir / name / 'rtabmap.db') + (
        ' --Mem/GenerateIds true --RGBD/OptimizeFromGraphEnd false --Vis/MinInliers 20'
        ' --Rtabmap/DetectionRate 2 --Marker/MaxRange 3 '
        + LaunchConfiguration('rtabmap_args').perform(context))
    vslam = Path(FindPackageShare('aerobloom_bringup').perform(context)) / 'launch' / 'vslam.launch.py'
    # The navigator and the inspector both turn the Tello's height into map heights
    takeoff_height = float(LaunchConfiguration('takeoff_height').perform(context))
    arg = lambda name: LaunchConfiguration(name).perform(context)
    localizer = arg('localizer') == 'true'
    camera_info = arg('camera_info_file') or str(CONFIG / 'tello_camera.yaml')
    return [IncludeLaunchDescription(
        PythonLaunchDescriptionSource(str(vslam)),
        launch_arguments={
            'map': name,
            'maps_dir': str(maps_dir),
            'localize': 'true',
            'fresh_map': 'false',
            'nav': 'true',
            'rtabmap_extra': extra,
            # The map is fixed while localizing: show and plan on the full-detail exports
            # (map_publisher) rather than RTAB-Map's live, thinned map, which also saves
            # RTAB-Map rebuilding it on every update
            'map_topics': '/map_static',
            'rviz_config': 'navigation.rviz',
            'model': arg('model'),
            'takeoff_height': str(takeoff_height),
            'tello': arg('tello'),
            'camera_info_file': camera_info,
            'max_depth': arg('max_depth'),
            'rviz': arg('rviz'),
            'odometry': arg('odometry'),
            'camera_pitch': arg('camera_pitch'),
            # The localizer owns map -> odom, from RTAB-Map's localizations and more
            'publish_tf_map': 'false' if localizer else 'true',
        }.items(),
    )] + tag_frames(maps_dir / name) + [Node(
        package='aerobloom_navigation', executable='map_publisher', output='screen',
        parameters=[{'map': name, 'maps_dir': str(maps_dir)}]),
    ] + ([Node(
        package='aerobloom_navigation', executable='localizer', output='screen',
        parameters=[{'start_waypoint': arg('start_at'), 'takeoff_height': takeoff_height,
                     'waypoints_file': str(maps_dir / name / 'waypoints.yaml')}])]
         if localizer else []) + inspection(
        name, str(maps_dir), camera=True, backend=arg('backend'), camera_info=camera_info,
        tag_roles_file=arg('tag_roles_file'), takeoff_height=takeoff_height,
        # Don't fly off until the drone has been localized on the map
        **({'localization_fix_topic': '/localization/fix'} if localizer
           else {'localization_topic': '/rtabmap/info'}))


def inspection(name, maps_dir, camera, backend=None, camera_info='', tag_roles_file='',
               **params):
    """The inspector, set up from config/inspection.yaml, and with a camera the nodes
    that work on its images: tag_detector, video_recorder and video_uploader."""
    roles = {'tag_roles_file': tag_roles_file} if tag_roles_file else {}
    nodes = [Node(
        package='aerobloom_navigation', executable='inspector', output='screen',
        parameters=[str(CONFIG / 'inspection.yaml'),
                    {'map_name': name, 'maps_dir': maps_dir,
                     'map_topic': '/map_static/octomap_occupied_space', **roles, **params}])]
    if camera:
        nodes += [
            Node(package='aerobloom_perception', executable='tag_detector', output='screen',
                 parameters=[{'camera_info_file': camera_info or str(CONFIG / 'tello_camera.yaml')}]),
            Node(package='aerobloom_drone', executable='video_recorder', output='screen'),
            Node(package='aerobloom_bridge', executable='video_uploader', output='screen',
                 parameters=[{'backend': backend, **roles}]),
        ]
    return nodes


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument('map', description='Saved map to navigate on (a folder under maps_dir).'),
        DeclareLaunchArgument('maps_dir', default_value=str(MAPS_DIR)),
        DeclareLaunchArgument('backend', default_value='http://localhost:8000',
                              description='Dashboard backend: the live camera and the inspection photos go to it.'),
        DeclareLaunchArgument(
            'model', default_value='depth-anything/Depth-Anything-V2-Metric-Indoor-Small-hf',
            description='Use the same depth model the map was built with.'),
        DeclareLaunchArgument(
            'takeoff_height', default_value='0.0',
            description='m above the floor the drone takes off from, e.g. a dock on a table; '
                        'sets it on both the navigator and the inspector.'),
        DeclareLaunchArgument(
            'rtabmap_args', default_value='',
            description="More RTAB-Map parameters, last so they win, e.g. "
                        "'--RGBD/LocalizationPriorError 0.01'."),
        DeclareLaunchArgument(
            'localizer', default_value='true',
            description='Localize with the localizer (RTAB-Map, tags, 2D Pose Estimate and '
                        'start_at); false: RTAB-Map alone.'),
        DeclareLaunchArgument(
            'start_at', default_value='',
            description="Waypoint the drone starts on, e.g. home for the dock: it's localized "
                        "there from the start."),
        DeclareLaunchArgument('tello', default_value='true',
                              description='Start the Tello camera node (false: the sim).'),
        DeclareLaunchArgument('camera_info_file', default_value='',
                              description="Camera calibration; empty: the Tello's."),
        DeclareLaunchArgument('max_depth', default_value='6.0'),
        DeclareLaunchArgument('tag_roles_file', default_value='',
                              description="Which tag is which plant; empty: config/tag_roles.yaml."),
        DeclareLaunchArgument('rviz', default_value='true'),
        DeclareLaunchArgument('camera_pitch', default_value='0.0',
                              description='How far the camera points down, rad.'),
        DeclareLaunchArgument(
            'odometry', default_value='camera',
            description="How the drone tracks its motion between fixes: camera (RTAB-Map's "
                        "visual odometry) or tello (the Tello's own speeds and compass)."),
        OpaqueFunction(function=include_vslam),
    ])
