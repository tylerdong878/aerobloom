import math

import numpy as np
import pytest
import rclpy
from aerobloom_interfaces.msg import TagDetection, TagDetections
from geometry_msgs.msg import TransformStamped
from rclpy.parameter import Parameter

from aerobloom_navigation.localizer import Localizer, planar_matrix


@pytest.fixture
def node():
    rclpy.init()
    n = Localizer()
    n.odom = planar_matrix(1.0, 0.0, 1.0, 0.0)   # odom -> base_link, set by each test
    n.odom_base = lambda stamp=None: n.odom
    n.fixes = []
    n.fix_pub_.publish = n.fixes.append
    yield n
    n.destroy_node()
    rclpy.shutdown()


def where(n):
    return n.current(n.odom)


def test_first_fix_is_taken_whole(node):
    node.fix("tag 20", None, planar_matrix(3.0, 2.0, 1.0, math.pi / 2))
    pose = where(node)
    assert pose[:2, 3] == pytest.approx([3.0, 2.0])
    assert math.atan2(pose[1, 0], pose[0, 0]) == pytest.approx(math.pi / 2)
    assert len(node.fixes) == 1


def test_close_fixes_are_blended(node):
    node.fix("tag 20", None, planar_matrix(3.0, 2.0, 1.0, 0.0))
    node.fix("tag 20", None, planar_matrix(3.2, 2.0, 1.0, 0.0))
    assert where(node)[0, 3] == pytest.approx(3.0 + 0.4 * 0.2)


def test_a_far_fix_waits_for_another_source_to_agree(node):
    node.fix("tag 20", None, planar_matrix(3.0, 2.0, 1.0, 0.0))
    node.fix("RTAB-Map", None, planar_matrix(5.0, 2.0, 1.0, 0.0))
    assert where(node)[0, 3] == pytest.approx(3.0)
    node.fix("RTAB-Map", None, planar_matrix(5.0, 2.0, 1.0, 0.0))
    assert where(node)[0, 3] == pytest.approx(3.0), "the same source again isn't a second opinion"
    node.fix("tag 21", None, planar_matrix(5.1, 2.0, 1.0, 0.0))
    assert where(node)[0, 3] == pytest.approx(5.1)


def test_sitting_still_doesnt_widen_the_gate(node):
    node.fix("tag 20", None, planar_matrix(3.0, 2.0, 1.0, 0.0))
    node.fixed_at_ -= 20
    node.fix("RTAB-Map", None, planar_matrix(3.9, 2.0, 1.0, 0.0))
    assert where(node)[0, 3] == pytest.approx(3.0)


def test_when_stuck_the_same_source_twice_will_do(node):
    node.fix("tag 20", None, planar_matrix(3.0, 2.0, 1.0, 0.0))
    node.fixed_at_ -= 30
    node.fix("RTAB-Map", None, planar_matrix(6.0, 2.0, 1.0, 0.0))
    node.fix("RTAB-Map", None, planar_matrix(6.1, 2.0, 1.0, 0.0))
    assert where(node)[0, 3] == pytest.approx(6.1)


def test_rtabmap_waits_while_a_tag_has_it(node):
    node.fix("tag 20", None, planar_matrix(3.0, 2.0, 1.0, 0.0))
    from geometry_msgs.msg import PoseWithCovarianceStamped
    msg = PoseWithCovarianceStamped()
    msg.pose.pose.position.x, msg.pose.pose.position.y, msg.pose.pose.position.z = 3.3, 2.0, 1.0
    msg.pose.pose.orientation.w = 1.0
    node.rtabmap_callback(msg)
    assert where(node)[0, 3] == pytest.approx(3.0)


def test_a_2d_pose_estimate_is_always_taken(node):
    node.fix("tag 20", None, planar_matrix(3.0, 2.0, 1.0, 0.0))
    node.fix("2D Pose Estimate", None, planar_matrix(-4.0, 1.0, 1.0, math.pi), always=True)
    assert where(node)[:2, 3] == pytest.approx([-4.0, 1.0])


def test_odometry_carries_the_fix(node):
    node.fix("tag 20", None, planar_matrix(3.0, 2.0, 1.0, math.pi / 2))
    node.odom = planar_matrix(1.0, 0.0, 1.0, 0.0) @ planar_matrix(0.5, 0.0, 0.0, 0.0)
    # Half a metre forward, and forward is +y on the map
    assert where(node)[:2, 3] == pytest.approx([3.0, 2.5])


def test_starts_at_a_waypoint(tmp_path):
    (tmp_path / "waypoints.yaml").write_text("waypoints:\n  home: {x: 2.0, y: -1.0, z: 0.8, yaw: 1.571}\n")
    rclpy.init()
    n = Localizer()
    n.set_parameters([Parameter("start_waypoint", value="home"),
                      Parameter("waypoints_file", value=str(tmp_path / "waypoints.yaml"))])
    n.start_ = n.start_pose()
    n.odom_base = lambda stamp=None: planar_matrix(0.0, 0.0, 0.05, 0.0)
    n.publish()
    assert n.current(planar_matrix(0.0, 0.0, 0.05, 0.0))[:2, 3] == pytest.approx([2.0, -1.0])
    # Only assumed: the first real fix nearby replaces it, even 1.4 m off
    n.fix("RTAB-Map", None, planar_matrix(3.2, -0.2, 0.05, 1.3))
    assert n.current(planar_matrix(0.0, 0.0, 0.05, 0.0))[:2, 3] == pytest.approx([3.2, -0.2])
    n.destroy_node()
    rclpy.shutdown()


def static(parent, child, xyz, quat):
    t = TransformStamped()
    t.header.frame_id, t.child_frame_id = parent, child
    t.transform.translation.x, t.transform.translation.y, t.transform.translation.z = xyz
    (t.transform.rotation.x, t.transform.rotation.y,
     t.transform.rotation.z, t.transform.rotation.w) = quat
    return t


def test_a_tag_seen_ahead_puts_the_drone_in_front_of_it(node):
    # Tag 20 at (2, 0, 1) facing -x (its z axis out of the face): yaw 90 deg then roll -90
    # deg turns z out of the face toward -x with y up, as tag_poses.yaml has it
    r = np.array([[0, 0, -1], [-1, 0, 0], [0, 1, 0]], float)
    w = math.sqrt(1 + np.trace(r)) / 2
    q = ((r[2, 1] - r[1, 2]) / (4 * w), (r[0, 2] - r[2, 0]) / (4 * w), (r[1, 0] - r[0, 1]) / (4 * w), w)
    node.tf_.set_transform_static(static("map", "tag_20", (2.0, 0.0, 1.0), q), "test")
    # Camera optical frame (z forward, x right, y down) on the body (x forward, z up)
    node.tf_.set_transform_static(static("base_link", "cam", (0.0, 0.0, 0.0), (-0.5, 0.5, -0.5, 0.5)), "test")
    # Seen 1.5 m straight ahead, facing the camera: the tag's z axis points back at it
    det = TagDetection(id=20, size_px=80.0)
    det.pose.position.z = 1.5
    det.pose.orientation.x, det.pose.orientation.w = 1.0, 0.0   # 180 deg about x: z toward the camera
    msg = TagDetections(tags=[det])
    msg.header.frame_id = "cam"
    node.tags_callback(msg)
    pose = where(node)
    assert pose[:3, 3] == pytest.approx([0.5, 0.0, 1.0], abs=1e-6)
    assert math.atan2(pose[1, 0], pose[0, 0]) == pytest.approx(0.0, abs=1e-6)
