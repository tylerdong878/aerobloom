"""Whole inspections on the dry run's pretend drone, which stands in for the Tello and
tag_detector, with a fake video_recorder. About a minute each."""
import threading
import time

import numpy as np
import pytest
import rclpy
import yaml
from aerobloom_interfaces.action import InspectPlant
from aerobloom_interfaces.srv import StartRecording
from geometry_msgs.msg import TransformStamped
from rclpy.action import ActionClient
from rclpy.executors import MultiThreadedExecutor
from rclpy.node import Node
from std_srvs.srv import Trigger
from tf2_ros import StaticTransformBroadcaster

from aerobloom_navigation.dry_run import DryRun
from aerobloom_navigation.inspector import Inspector
from aerobloom_navigation.navigator import Navigator

TAG = (3.0, 0.0, 0.9)
FACING_MINUS_X = (0.0, -0.70711, 0.0, 0.70711)  # tag z axis (its face) points to -x


def write_ply(path, points):
    header = (f"ply\nformat ascii 1.0\nelement vertex {len(points)}\n"
              "property float x\nproperty float y\nproperty float z\nend_header\n")
    path.write_text(header + "\n".join(f"{x:.3f} {y:.3f} {z:.3f}" for x, y, z in points) + "\n")


def make_map(folder, tag_id):
    """A floor, a pot under the plant's tag, and a back wall."""
    folder.mkdir(parents=True)
    g = np.arange(-1.5, 4.5, 0.1)
    floor = [(x, y, 0.0) for x in g for y in np.arange(-2.0, 2.0, 0.1)]
    pot = [(x, y, z) for x in np.arange(2.9, 3.3, 0.05) for y in np.arange(-0.2, 0.2, 0.05)
           for z in np.arange(0.0, 0.5, 0.05)]
    wall = [(4.4, y, z) for y in np.arange(-2.0, 2.0, 0.1) for z in np.arange(0.0, 2.0, 0.1)]
    points = floor + pot + wall
    write_ply(folder / "map_obstacles.ply", points)
    write_ply(folder / "map_cloud.ply", points)
    (folder / "tag_poses.yaml").write_text(yaml.safe_dump(
        {"tags": {tag_id: {"position": list(TAG), "orientation": list(FACING_MINUS_X)}}}))


class FakeRecorder(Node):
    def __init__(self):
        super().__init__("fake_recorder")
        self.started, self.stopped, self.photos = [], 0, 0
        self.recording = False
        self.create_service(StartRecording, "record/start", self.start)
        self.snapshot_service = self.create_service(Trigger, "record/snapshot", self.snapshot)
        self.create_service(Trigger, "record/stop", self.stop)

    def start(self, req, res):
        self.started.append(req.name)
        self.recording = True
        res.success, res.message, res.path = True, "Recording", "/videos/plant_1.mp4"
        return res

    def snapshot(self, _, res):
        if not self.recording:
            res.success, res.message = False, "Not recording"
            return res
        self.photos += 1
        res.success, res.message = True, f"/videos/plant_1_{self.photos}.jpg"
        return res

    def stop(self, _, res):
        self.recording = False
        self.stopped += 1
        res.success, res.message = True, "/videos/plant_1.mp4"
        return res


class Mission:
    def __init__(self, tmp_path, seen_tag_id=20, aim_cm=None, plant_tag=20, **inspector_params):
        make_map(tmp_path / "maps" / "test", seen_tag_id)
        if aim_cm is not None or plant_tag != 20:
            roles = tmp_path / "tag_roles.yaml"
            roles.write_text(yaml.safe_dump({"dock": 0, "plants": {
                "plant_1": {"tag": plant_tag, "bed_id": None, "aim_cm": aim_cm or [0, 0]}}}))
            inspector_params["tag_roles_file"] = str(roles)
        maps = str(tmp_path / "maps")
        params = {
            "dry_run": {"map": "test", "maps_dir": maps, "start": [0.0, 0.0, 1.0, 0.0]},
            "navigator": {"map_name": "test", "maps_dir": maps,
                          "map_topic": "/map_static/octomap_occupied_space",
                          "free_topic": "/map_static/octomap_empty_space",
                          "max_speed": 0.5},
            "inspector": {"map_name": "test", "maps_dir": maps, "verify.search_after": 2.0,
                          "pattern.dwell_s": 0.3, "pattern.speed_cm_s": 25.0,
                          **inspector_params},
        }
        params_file = tmp_path / "params.yaml"
        params_file.write_text(yaml.safe_dump(
            {name: {"ros__parameters": p} for name, p in params.items()}))
        rclpy.init(args=["--ros-args", "--params-file", str(params_file)],
                   domain_id=int(time.time()) % 100 + 101)

        self.client_node = Node("test_client")
        tag = TransformStamped()
        tag.header.frame_id, tag.child_frame_id = "map", "tag_20"
        tag.transform.translation.x, tag.transform.translation.y, tag.transform.translation.z = TAG
        r = tag.transform.rotation
        r.x, r.y, r.z, r.w = FACING_MINUS_X
        self.tf_ = StaticTransformBroadcaster(self.client_node)
        self.tf_.sendTransform(tag)
        self.recorder = FakeRecorder()
        self.nodes = [DryRun(prefix="/map_static"), Navigator(), Inspector(), self.recorder,
                      self.client_node]
        self.executor = MultiThreadedExecutor()
        for n in self.nodes:
            self.executor.add_node(n)
        self.thread = threading.Thread(target=self.executor.spin, daemon=True)
        self.thread.start()
        self.client = ActionClient(self.client_node, InspectPlant, "inspect_plant")
        assert self.client.wait_for_server(timeout_sec=10)
        self.states = []

    def send(self, plant="plant_1"):
        def feedback(msg):
            if not self.states or self.states[-1] != msg.feedback.state:
                self.states.append(msg.feedback.state)
        handle = wait(self.client.send_goal_async(
            InspectPlant.Goal(plant_id=plant), feedback_callback=feedback), 10)
        assert handle.accepted
        return handle

    def close(self):
        self.executor.shutdown()
        for n in self.nodes:
            n.destroy_node()
        rclpy.shutdown()
        self.thread.join(timeout=5)


def wait(future, timeout):
    end = time.monotonic() + timeout
    while not future.done():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.05)
    return future.result()


def photo_heights(mission):
    """The drone's height at each photo, filled in as the recorder takes them."""
    heights = []
    original = mission.recorder.snapshot

    def snapshot(req, res):
        pose = mission.nodes[2].pose()
        heights.append(pose[0][2])
        return original(req, res)
    mission.recorder.snapshot = snapshot
    mission.recorder.destroy_service(mission.recorder.snapshot_service)
    mission.recorder.create_service(Trigger, "record/snapshot", snapshot)
    return heights


@pytest.fixture
def mission(tmp_path, request):
    m = Mission(tmp_path, **getattr(request, "param", {}))
    yield m
    m.close()


def test_inspects_plant_and_films_only_the_square(mission):
    result = wait(mission.send().get_result_async(), 180)
    assert result.result.success, result.result.error
    assert result.result.video_path == "/videos/plant_1.mp4"
    # Head-on, then the square's 4 corners (it ends on the first one again: no repeat)
    assert list(result.result.photos) == [f"/videos/plant_1_{n}.jpg" for n in range(1, 6)]
    assert mission.recorder.started == ["plant_1"] and mission.recorder.stopped == 1
    for state in ("NAVIGATE", "VERIFY_TAG", "ALIGN", "PATTERN", "RETURN_TO_DOCK", "LAND"):
        assert state in mission.states, mission.states


@pytest.mark.parametrize("mission", [{"aim_cm": [0, 20]}], indirect=True)
def test_photos_are_aimed_at_the_plant_not_the_tag(mission):
    heights = photo_heights(mission)
    result = wait(mission.send().get_result_async(), 180)
    assert result.result.success, result.result.error
    assert len(result.result.photos) == 5
    # ALIGN centres the tag in the camera, so the photos are 20 cm above the tag: head-on
    # at the plant's centre, and the corners around it
    assert heights[0] == pytest.approx(TAG[2] + 0.2, abs=0.07)
    assert np.mean(heights) == pytest.approx(TAG[2] + 0.2, abs=0.07)


@pytest.mark.parametrize("mission", [{"seen_tag_id": 21, "on_failure": "hover"}],
                         indirect=True)
def test_wrong_tag_is_never_filmed(mission):
    result = wait(mission.send().get_result_async(), 180)
    assert not result.result.success
    assert "VERIFY_TAG" in result.result.error and "not seen" in result.result.error
    assert mission.recorder.started == []


def test_cancel_mid_pattern_stops_filming(mission):
    handle = mission.send()
    end = time.monotonic() + 180
    while "PATTERN" not in mission.states:
        assert time.monotonic() < end, mission.states
        time.sleep(0.1)
    time.sleep(1.0)
    wait(handle.cancel_goal_async(), 10)
    result = wait(handle.get_result_async(), 20)
    assert not result.result.success and "cancelled" in result.result.error
    assert mission.recorder.started == ["plant_1"] and mission.recorder.stopped == 1


def test_unknown_plant(mission):
    result = wait(mission.send("plant_99").get_result_async(), 10)
    assert not result.result.success and "Unknown plant" in result.result.error


@pytest.mark.parametrize("mission", [{"aim_cm": [0, -35]}], indirect=True)
def test_square_too_close_to_the_floor_is_raised(mission):
    heights = photo_heights(mission)
    result = wait(mission.send().get_result_async(), 180)
    assert result.result.success, result.result.error
    # Aimed 35 cm under the tag (0.9 m up), its lowest corner would be 35 cm over the floor;
    # raised 15 cm to keep pattern.min_tof_cm (50), the head-on photo is at 0.7 m
    assert heights[0] == pytest.approx(0.7, abs=0.07)
    assert min(heights) == pytest.approx(0.5, abs=0.07)


@pytest.mark.parametrize("mission", [{"aim_cm": [0, -50]}], indirect=True)
def test_square_far_too_low_is_refused_before_flying_there(mission):
    result = wait(mission.send().get_result_async(), 20)
    assert not result.result.success
    error = result.result.error
    assert error.startswith("TAKEOFF") and "aim_cm: [0, -20]" in error, error
    assert "NAVIGATE" not in mission.states and mission.recorder.started == []


@pytest.mark.parametrize("mission", [{"plant_tag": 22}], indirect=True)
def test_tag_missing_from_the_map_is_refused_before_flying(mission):
    result = wait(mission.send().get_result_async(), 20)
    assert not result.result.success
    error = result.result.error
    assert error.startswith("TAKEOFF") and "tag 22 isn't on map" in error, error
    assert "NAVIGATE" not in mission.states


LOCALIZING = {"localization_topic": "/rtabmap/info", "timeout.takeoff": 6.0}


@pytest.mark.parametrize("mission", [LOCALIZING], indirect=True)
def test_waits_for_rtabmap_to_localize_before_flying_off(mission):
    from rtabmap_msgs.msg import Info
    info = mission.client_node.create_publisher(Info, "/rtabmap/info", 10)
    handle = mission.send()
    time.sleep(2.5)
    assert "NAVIGATE" not in mission.states, mission.states    # hovering, waiting
    info.publish(Info())                                       # odometry only: not yet
    # A mapped tag seen again, but RTAB-Map rejected the localization it gave: not yet
    info.publish(Info(landmark_id=20, stats_keys=["Loop/RejectedHypothesis/"],
                      stats_values=[1.0]))
    time.sleep(0.5)
    assert "NAVIGATE" not in mission.states, mission.states
    for _ in range(5):
        info.publish(Info(loop_closure_id=7))                  # matched the map
        time.sleep(0.1)
    result = wait(handle.get_result_async(), 180)
    assert result.result.success, result.result.error


@pytest.mark.parametrize("mission", [LOCALIZING], indirect=True)
def test_never_localized_never_flies_off(mission):
    result = wait(mission.send().get_result_async(), 20)
    assert not result.result.success
    # The pretend drone starts in the air, as if teleop took off: it hovers for teleop
    assert "hasn't localized" in result.result.error, result.result.error
    assert "NAVIGATE" not in mission.states and mission.recorder.started == []
