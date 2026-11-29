"""The square the inspector films a plant from. No ROS here, so it can be tested offline."""
import math

import numpy as np

STEPS = {"right": (1.0, 0.0), "left": (-1.0, 0.0), "up": (0.0, 1.0), "down": (0.0, -1.0)}


def square(side, sequence, centered):
    """The pattern as (right, up) offsets in metres from where it starts, each with whether
    to dwell there. Not centered: the start is the first corner. Centered: the square sits
    around the start, so it first moves to a corner and finishes back at the start."""
    unknown = [s for s in sequence if s not in STEPS]
    if unknown:
        raise ValueError(f"Unknown pattern moves {unknown}; use {', '.join(STEPS)}")
    corners = [np.zeros(2)]
    for s in sequence:
        corners.append(corners[-1] + np.array(STEPS[s]) * side)
    corners = np.array(corners)
    if not centered:
        return [(c, True) for c in corners]
    shift = -(corners.min(axis=0) + corners.max(axis=0)) / 2.0
    return [(c + shift, True) for c in corners] + [(np.zeros(2), False)]


def aimed(pattern, aim):
    """The pattern moved to sit around the plant instead of where it starts: aim is the
    plant's (right, up) offset in metres from there. Starts by flying to the plant's centre
    and dwelling there, for the head-on view."""
    aim = np.asarray(aim, float)
    return [(aim, True)] + [(offset + aim, dwell) for offset, dwell in pattern]


def lift(lowest, ground, min_height, max_lift):
    """How far to raise the square so its lowest point stays min_height above the ground
    under it: 0 if it already does, None if that would take more than max_lift. Metres."""
    short = min_height - (lowest - ground)
    if short <= 0:
        return 0.0
    return short if short <= max_lift + 1e-9 else None


def in_map(offsets, centre, yaw):
    """(right, up) offsets around centre to map points, for a drone facing yaw."""
    right = np.array([math.sin(yaw), -math.cos(yaw), 0.0])
    up = np.array([0.0, 0.0, 1.0])
    return np.array([np.asarray(centre, float) + r * right + u * up for r, u in offsets])
