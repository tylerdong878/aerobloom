"""The whole drone stack on the simulator: no Tello, no VSLAM.

    ros2 launch aerobloom_sim sim.launch.py
    ros2 action send_goal --feedback /inspect_plant \
      aerobloom_interfaces/action/InspectPlant "{plant_id: plant_1}"

The sim garden is exported as a map (maps/sim_garden) on every launch, and the sim drone
publishes its true pose as map -> base_link where RTAB-Map would. Everything else is the
real thing: tag_detector on the rendered camera, navigator, inspector, video_recorder,
video_uploader, and the dashboard bridge. RViz shows the map, the plan and the drone's
camera; the sim window shows the drone from behind and flies it like keyboard_teleop
(don't run both), and changes the simulated garden.

The dashboard's Simulation garden (`uv run seed_sim_garden.py <email>` in app/backend)
has the sim's five beds: it writes sim/garden.json with their ids and the sim's device
tokens, which this launch puts in the tag roles and the drone nodes' AEROBLOOM_DEVICE_TOKEN,
so flying to a bed from the dashboard flies there and the photos land on that bed. Sim photos and
videos go to media/sim_inspections, never to the real drone's media/inspections. It also
runs the simulated garden (the garden node: clock, season, weather, snow, and the five
beds' Caretakers) unless garden:=false. Its settings are in the sim: the sim window's
Garden panel and keys, or `ros2 param set /garden weather rainy`; the dashboard only gets
the Caretakers' sensor readings. The cameras draw the garden's time of day, season and
weather.
"""

import json
import os
import sys
from pathlib import Path

import yaml

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, OpaqueFunction
from launch.conditions import IfCondition
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.substitutions import FindPackageShare

# Resolves into src/ because the workspace is built with --symlink-install
HERE = Path(__file__).resolve()
MAPS_DIR = HERE.parents[3] / 'maps'
# Not media/inspections: sim photos must never be uploaded to the real dashboard
MEDIA_DIR = HERE.parents[3] / 'media' / 'sim_inspections'
SIM_SRC = HERE.parents[5] / 'sim' / 'src'
CONFIG = HERE.parents[1] / 'config'
CAMERA = {'TELLO_SIM': 'fpv', 'TELLO_SIM_RES': '960x720', 'TELLO_SIM_FOV': '54.449',
          'TELLO_SIM_HUD': '0'}


def sim_garden(sim_dir):
    """The tag roles and drone token for the dashboard's Simulation garden, from
    sim/garden.json (seed_sim_garden.py): the sim's tag roles with that garden's bed ids,
    written next to it, and AEROBLOOM_DEVICE_TOKEN for the drone nodes. Without the file,
    the plain tag roles, and the nodes warn that the backend refuses them."""
    roles = CONFIG / 'tag_roles.yaml'
    try:
        garden = json.loads((sim_dir / 'garden.json').read_text())
    except (OSError, ValueError):
        print('[sim] No sim/garden.json yet: run `uv run seed_sim_garden.py <email>` in '
              'app/backend to connect the sim to the dashboard')
        return str(roles), {}
    plan = yaml.safe_load(roles.read_text())
    for plant, bed_id in garden.get('beds', {}).items():
        if plant in plan.get('plants', {}):
            plan['plants'][plant]['bed_id'] = bed_id
    generated = sim_dir / 'tag_roles.generated.yaml'
    generated.write_text('# Made by sim.launch.py from tag_roles.yaml and sim/garden.json\n'
                         + yaml.safe_dump(plan, sort_keys=False))
    token = os.environ.get('AEROBLOOM_DEVICE_TOKEN') or garden.get('drone', '')
    return str(generated), ({'AEROBLOOM_DEVICE_TOKEN': token} if token else {})


def sim_stack(context):
    name = LaunchConfiguration('map').perform(context)
    maps_dir = Path(LaunchConfiguration('maps_dir').perform(context))
    backend = LaunchConfiguration('backend').perform(context)

    sys.path.insert(0, str(SIM_SRC))
    from sim import export_map
    export_map.export(maps_dir / name)

    env = {**CAMERA, 'PYTHONPATH': os.pathsep.join(
        [str(SIM_SRC)] + [p for p in os.environ.get('PYTHONPATH', '').split(os.pathsep) if p])}
    roles, drone_env = sim_garden(SIM_SRC.parent)
    inspection_yaml = Path(FindPackageShare('aerobloom_bringup').find('aerobloom_bringup')) \
        / 'config' / 'inspection.yaml'
    maps = {'map_topic': '/map_static/octomap_occupied_space',
            'free_topic': '/map_static/octomap_empty_space'}

    return [
        Node(package='aerobloom_sim', executable='sim_drone', output='screen',
             parameters=[{'tag_poses_file': str(maps_dir / name / 'tag_poses.yaml'),
                          'publish_raw': True}],  # for RViz's camera panel
             additional_env=env),
        Node(package='aerobloom_sim', executable='sim_window', output='screen',
             additional_env={'TELLO_SIM_RES': '1280x720', 'PYTHONPATH': env['PYTHONPATH']},
             condition=IfCondition(LaunchConfiguration('window'))),
        Node(package='aerobloom_navigation', executable='drone_marker'),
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
        Node(package='aerobloom_drone', executable='video_recorder', output='screen',
             parameters=[{'media_dir': str(MEDIA_DIR)}]),
        Node(package='aerobloom_bridge', executable='video_uploader', output='screen',
             parameters=[{'backend': backend, 'tag_roles_file': roles,
                          'media_dir': str(MEDIA_DIR)}],
             additional_env=drone_env),
        Node(package='aerobloom_bridge', executable='dashboard_bridge', output='screen',
             parameters=[{'backend': backend, 'tag_roles_file': roles}],
             additional_env=drone_env,
             condition=IfCondition(LaunchConfiguration('dashboard'))),
        Node(package='aerobloom_sim', executable='garden', output='screen',
             parameters=[{'backend': backend}],
             additional_env={'PYTHONPATH': env['PYTHONPATH']},
             condition=IfCondition(LaunchConfiguration('garden'))),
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
        DeclareLaunchArgument('window', default_value='true',
                              description='The sim window: chase cam, teleop and garden controls.'),
        DeclareLaunchArgument('garden', default_value='true',
                              description='Simulate the garden: clock, season, weather, and the '
                                          'beds\' Caretakers (soil, pumps).'),
        OpaqueFunction(function=sim_stack),
        Node(package='rviz2', executable='rviz2',
             arguments=['-d', PathJoinSubstitution(
                 [FindPackageShare('aerobloom_sim'), 'rviz', 'sim.rviz'])],
             condition=IfCondition(LaunchConfiguration('rviz'))),
    ])
