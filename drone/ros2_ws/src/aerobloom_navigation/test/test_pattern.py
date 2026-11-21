import math

import numpy as np
import pytest

from aerobloom_navigation.pattern import aimed, in_map, lift, square


def test_centered_square_goes_round_the_start_and_back():
    points = square(0.4, ["right", "down", "left", "up"], centered=True)
    offsets = np.array([p for p, _ in points])
    # First to the top-left corner, round the square, back to it, then home
    np.testing.assert_allclose(offsets, [[-0.2, 0.2], [0.2, 0.2], [0.2, -0.2], [-0.2, -0.2],
                                         [-0.2, 0.2], [0.0, 0.0]], atol=1e-9)
    assert [dwell for _, dwell in points] == [True] * 5 + [False]


def test_uncentered_square_starts_here():
    offsets = np.array([p for p, _ in square(0.4, ["right", "down", "left", "up"], False)])
    np.testing.assert_allclose(offsets[0], [0.0, 0.0])
    np.testing.assert_allclose(offsets[-1], [0.0, 0.0], atol=1e-9)
    assert offsets[:, 0].max() == pytest.approx(0.4)
    assert offsets[:, 1].min() == pytest.approx(-0.4)


def test_unknown_move():
    with pytest.raises(ValueError):
        square(0.4, ["right", "sideways"], True)


def test_in_map_right_is_to_the_drones_right():
    # Facing +y (yaw 90 deg), right is +x
    centre = np.array([1.0, 2.0, 0.5])
    p = in_map([(0.4, 0.0), (0.0, 0.3)], centre, math.pi / 2)
    np.testing.assert_allclose(p[0], [1.4, 2.0, 0.5], atol=1e-9)
    np.testing.assert_allclose(p[1], [1.0, 2.0, 0.8], atol=1e-9)
    # Facing +x (yaw 0), right is -y
    np.testing.assert_allclose(in_map([(0.4, 0.0)], centre, 0.0)[0], [1.0, 1.6, 0.5], atol=1e-9)


def test_aimed_square_sits_around_the_plant():
    points = aimed(square(0.4, ["right", "down", "left", "up"], centered=True), (0.0, 0.25))
    offsets = np.array([p for p, _ in points])
    np.testing.assert_allclose(offsets[0], [0.0, 0.25])     # head-on at the plant first
    np.testing.assert_allclose(offsets[1], [-0.2, 0.45])
    np.testing.assert_allclose(offsets[-1], [0.0, 0.25])    # and finishes there
    assert [dwell for _, dwell in points] == [True] * 6 + [False]


def test_lift_keeps_the_square_off_the_ground():
    # Lowest corner 70 cm over the floor: high enough already
    assert lift(0.7, 0.0, 0.5, 0.2) == 0.0
    # 40 cm: raise it 10 cm
    assert lift(0.4, 0.0, 0.5, 0.2) == pytest.approx(0.1)
    # Exactly the most it may be raised
    assert lift(0.3, 0.0, 0.5, 0.2) == pytest.approx(0.2)
    # 10 cm: would take 40 cm, more than allowed
    assert lift(0.1, 0.0, 0.5, 0.2) is None
    # The ground is wherever the ToF says, e.g. a table 0.7 m up
    assert lift(1.0, 0.7, 0.5, 0.3) == pytest.approx(0.2)
