"""Publish a saved map's exports, optionally with a pretend drone.

    ros2 launch aerobloom_bringup dry_run.launch.py map:=lab    # dry_run: no drone needed
    ros2 run aerobloom_navigation map_publisher --ros-args -p map:=lab

Publishes maps/<map>/map_obstacles.ply, map_free.ply and map_cloud.ply (latched) under
`topic_prefix`. dry_run uses /rtabmap, where RTAB-Map would publish them, and adds a
pretend drone that flies whatever cmd_vel the navigator sends, starting above the map
origin (where mapping began, so known free space), `start` z metres above the floor.
It also stands in for the Tello and tag_detector so the inspector can be tried: it takes
off and lands on tello/command, publishes tello/state, and reports the tags in
maps/<map>/tag_poses.yaml on tags/detections when its camera would see them.
map_publisher uses /map_static: when navigating on a saved map the map does not change,
so showing and planning on the full-detail exports beats RTAB-Map's live, thinned map.
"""
import math
import time
from pathlib import Path

import numpy as np
import rclpy
import yaml
from aerobloom_interfaces.msg import TagDetection, TagDetections, TelloState
from geometry_msgs.msg import TransformStamped, Twist
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, QoSProfile, ReliabilityPolicy
from sensor_msgs.msg import PointCloud2, PointField
from sensor_msgs_py import point_cloud2
from scipy.spatial.transform import Rotation
from std_msgs.msg import Header, String
from tf2_ros import StaticTransformBroadcaster, TransformBroadcaster

MAPS_DIR = Path(__file__).resolve().parents[3] / "maps"
PLY_TYPES = {"float": "<f4", "double": "<f8", "uchar": "u1", "uint8": "u1", "int": "<i4"}
# Tello forward camera: half fields of view, and base_link -> optical frame (x right, y down).
# The 960x720 stream at fx = fy = 933 px (tello_camera.yaml) sees about 54 x 42 deg
HALF_FOV = (math.atan(480 / 933.0), math.atan(360 / 933.0))
BODY_TO_OPTICAL = np.array([[0, -1, 0], [0, 0, -1], [1, 0, 0]], float)


def read_ply(path):
    """Vertices of a PCL-written PLY (ascii or binary little endian) as a structured array."""
    with open(path, "rb") as f:
        fmt, count, props = None, 0, []
        in_vertex = False
        while (line := f.readline().decode().strip()) != "end_header":
            words = line.split()
            if words[:1] == ["format"]:
                fmt = words[1]
            elif words[:2] == ["element", "vertex"]:
                count, in_vertex = int(words[2]), True
            elif words[:1] == ["element"]:
                in_vertex = False
            elif words[:1] == ["property"] and in_vertex:
                props.append((words[2], PLY_TYPES[words[1]]))
        dtype = np.dtype(props)
        if fmt == "ascii":
            rows = np.loadtxt(f, max_rows=count)
            return np.array([tuple(r) for r in rows], dtype=dtype)
        return np.frombuffer(f.read(count * dtype.itemsize), dtype=dtype)


def to_cloud(v, frame):
    header = Header(frame_id=frame)
    xyz = np.c_[v["x"], v["y"], v["z"]].astype(np.float32)
    if "red" not in v.dtype.names:
        return point_cloud2.create_cloud_xyz32(header, xyz)
    rgb = (v["red"].astype(np.uint32) << 16 | v["green"].astype(np.uint32) << 8
           | v["blue"].astype(np.uint32)).view(np.float32)
    points = np.empty(len(v), dtype=[("x", "<f4"), ("y", "<f4"), ("z", "<f4"), ("rgb", "<f4")])
    points["x"], points["y"], points["z"], points["rgb"] = xyz[:, 0], xyz[:, 1], xyz[:, 2], rgb
    fields = [PointField(name=n, offset=4 * i, datatype=PointField.FLOAT32, count=1)
              for i, n in enumerate(("x", "y", "z", "rgb"))]
    return point_cloud2.create_cloud(header, fields, points)


class DryRun(Node):
    def __init__(self, name="dry_run", prefix="/rtabmap", pretend_drone=True):
        super().__init__(name)
        self.declare_parameter("map", "lab")
        self.declare_parameter("maps_dir", str(MAPS_DIR))
        self.declare_parameter("start", [0.0, 0.0, 1.0, 0.0])
        self.declare_parameter("battery", 90)
        self.declare_parameter("topic_prefix", prefix)
        folder = Path(self.get_parameter("maps_dir").value) / self.get_parameter("map").value
        prefix = self.get_parameter("topic_prefix").value

        latched = QoSProfile(depth=1, durability=DurabilityPolicy.TRANSIENT_LOCAL,
                             reliability=ReliabilityPolicy.RELIABLE)
        obstacles, free = self.load_voxels(folder)
        floor = float(np.percentile(obstacles["z"], 2))
        # Phone-made maps start at hand height, so z=0 is not the floor; RViz draws its
        # grid in this frame to sit on the real floor
        ft = TransformStamped()
        ft.header.stamp = self.get_clock().now().to_msg()
        ft.header.frame_id, ft.child_frame_id = "map", "floor"
        ft.transform.translation.z = floor
        ft.transform.rotation.w = 1.0
        self.floor_tf_ = StaticTransformBroadcaster(self)
        self.floor_tf_.sendTransform(ft)
        self.pubs_ = []
        for v, topic in ((obstacles, f"{prefix}/octomap_occupied_space"),
                         (free, f"{prefix}/octomap_empty_space"),
                         (self.load(folder / "map_cloud.ply"), f"{prefix}/cloud_map")):
            if v is not None:
                pub = self.create_publisher(PointCloud2, topic, latched)
                pub.publish(to_cloud(v, "map"))
                self.pubs_.append(pub)
                self.get_logger().info(f"{len(v)} points on {topic}")
        if not pretend_drone:
            return

        x, y, z, yaw = self.get_parameter("start").value
        z += floor
        self.floor_ = floor
        self.pos_, self.yaw_ = np.array([x, y, z]), yaw
        self.cmd_, self.cmd_time_ = Twist(), 0.0
        self.flying_, self.climb_to_ = True, None
        self.battery_ = self.get_parameter("battery").value
        self.tags_ = self.load_tags(folder)
        self.tf_ = TransformBroadcaster(self)
        self.create_subscription(Twist, "cmd_vel", self.on_cmd, 10)
        self.create_subscription(String, "tello/command", self.on_command, 10)
        self.state_pub_ = self.create_publisher(TelloState, "tello/state", 10)
        self.tags_pub_ = self.create_publisher(TagDetections, "tags/detections", 10)
        self.create_timer(0.05, self.step)
        self.create_timer(0.1, self.publish_state)
        self.get_logger().info(f"Pretend drone at ({x:.2f}, {y:.2f}, {z:.2f}), "
                               f"tags {', '.join(map(str, self.tags_)) or 'none'}")

    @staticmethod
    def load(path):
        if not path.exists():
            raise FileNotFoundError(f"{path} missing; run export_map on that map first")
        return read_ply(path)

    def load_voxels(self, folder):
        """Occupied and free voxels. Older exports only have map_octomap.ply, where
        rtabmap-export paints the free voxels pure white."""
        if (folder / "map_obstacles.ply").exists():
            free = folder / "map_free.ply"
            obstacles = read_ply(folder / "map_obstacles.ply")
            return obstacles, read_ply(free) if free.exists() else None
        v = self.load(folder / "map_octomap.ply")
        white = (v["red"] == 255) & (v["green"] == 255) & (v["blue"] == 255)
        self.get_logger().warn("Old export: splitting map_octomap.ply by colour; "
                               "re-run export_map for exact obstacles")
        return v[~white], v[white] if white.any() else None

    @staticmethod
    def load_tags(folder):
        path = folder / "tag_poses.yaml"
        if not path.exists():
            return {}
        tags = (yaml.safe_load(path.read_text()) or {}).get("tags") or {}
        return {int(k): (np.array(v["position"]), Rotation.from_quat(v["orientation"]))
                for k, v in tags.items()}

    def on_cmd(self, msg):
        self.cmd_, self.cmd_time_ = msg, time.monotonic()

    def on_command(self, msg):
        self.get_logger().info(f"command: {msg.data}")
        if msg.data == "takeoff" and not self.flying_:
            self.flying_, self.climb_to_ = True, self.floor_ + 0.8
        elif msg.data == "land" and self.flying_:
            self.climb_to_ = self.floor_
        elif msg.data == "emergency":
            self.flying_, self.climb_to_ = False, None
            self.pos_[2] = self.floor_

    def publish_state(self):
        h = round((self.pos_[2] - self.floor_) * 100) if self.flying_ else 0
        self.state_pub_.publish(TelloState(
            yaw=round(-math.degrees(self.yaw_)), h=h, tof=max(10, h), bat=self.battery_))
        self.publish_tags()

    def publish_tags(self):
        """What tag_detector would report: tags in front of the camera, facing it."""
        msg = TagDetections()
        msg.header.stamp = self.get_clock().now().to_msg()
        msg.header.frame_id = "tello_camera_forward"
        yaw = Rotation.from_euler("z", self.yaw_)
        for tid, (pos, rot) in self.tags_.items():
            cam = BODY_TO_OPTICAL @ yaw.inv().apply(pos - self.pos_)
            if not 0.2 < cam[2] < 3.0:
                continue
            if abs(math.atan2(cam[0], cam[2])) > HALF_FOV[0] or \
                    abs(math.atan2(cam[1], cam[2])) > HALF_FOV[1]:
                continue
            if np.dot(rot.apply([0, 0, 1]), self.pos_ - pos) <= 0:
                continue
            det = TagDetection(id=tid)
            det.pose.position.x, det.pose.position.y, det.pose.position.z = map(float, cam)
            q = (Rotation.from_matrix(BODY_TO_OPTICAL) * yaw.inv() * rot).as_quat()
            o = det.pose.orientation
            o.x, o.y, o.z, o.w = map(float, q)
            det.center_x = float(cam[0] / cam[2] / math.tan(HALF_FOV[0]))
            det.center_y = float(cam[1] / cam[2] / math.tan(HALF_FOV[1]))
            det.size_px = float(0.15 * 933.0 / cam[2])
            msg.tags.append(det)
        self.tags_pub_.publish(msg)

    def step(self):
        dt = 0.05
        if self.climb_to_ is not None:
            # Taking off or landing: straight up or down, sticks ignored like the Tello does
            self.pos_[2] += float(np.clip(self.climb_to_ - self.pos_[2], -0.4 * dt, 0.6 * dt))
            if abs(self.climb_to_ - self.pos_[2]) < 1e-3:
                self.flying_ = self.climb_to_ > self.floor_
                self.climb_to_ = None
        c = (self.cmd_ if time.monotonic() - self.cmd_time_ < 0.5
             and self.flying_ and self.climb_to_ is None else Twist())
        cy, sy = math.cos(self.yaw_), math.sin(self.yaw_)
        # Same scale the navigator assumes: full stick = 1 m/s and 1.5 rad/s
        self.pos_ += np.array([cy * c.linear.x - sy * c.linear.y,
                               sy * c.linear.x + cy * c.linear.y, c.linear.z]) * dt
        self.yaw_ += c.angular.z * 1.5 * dt
        t = TransformStamped()
        t.header.stamp = self.get_clock().now().to_msg()
        t.header.frame_id, t.child_frame_id = "map", "base_link"
        t.transform.translation.x = float(self.pos_[0])
        t.transform.translation.y = float(self.pos_[1])
        t.transform.translation.z = float(self.pos_[2])
        t.transform.rotation.z = math.sin(self.yaw_ / 2)
        t.transform.rotation.w = math.cos(self.yaw_ / 2)
        self.tf_.sendTransform(t)


def main(args=None, **kwargs):
    rclpy.init(args=args)
    node = DryRun(**kwargs)
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


def map_publisher(args=None):
    main(args, name="map_publisher", prefix="/map_static", pretend_drone=False)


if __name__ == "__main__":
    main()
