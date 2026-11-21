"""Where the sun is and what the garden looks like on a given day, for a Boston-like year.

Shared by sim.caretaker (light on the beds) and the GPU renderer (sky, trees, crops,
grass). Standard library only.
"""

import math

LATITUDE = 42.4
SEASON_START = {"spring": (4, 15), "summer": (7, 15), "autumn": (10, 15), "winter": (1, 15)}


def season(when):
    return ("winter", "winter", "spring", "spring", "spring", "summer", "summer", "summer",
            "autumn", "autumn", "autumn", "winter")[when.month - 1]


def sun_position(when):
    """(elevation, azimuth) in degrees. Azimuth from north (+y), clockwise (east is +x)."""
    doy = when.timetuple().tm_yday
    hour = when.hour + when.minute / 60 + when.second / 3600
    decl = math.radians(23.44) * math.sin(2 * math.pi * (284 + doy) / 365)
    lat, angle = math.radians(LATITUDE), math.radians(15 * (hour - 12.5))
    elevation = math.asin(math.sin(lat) * math.sin(decl)
                          + math.cos(lat) * math.cos(decl) * math.cos(angle))
    from_south = math.atan2(math.sin(angle),
                            math.cos(angle) * math.sin(lat) - math.tan(decl) * math.cos(lat))
    return math.degrees(elevation), (math.degrees(from_south) + 180) % 360


def _ramp(x, start, end):
    t = min(1.0, max(0.0, (x - start) / (end - start)))
    return t * t * (3 - 2 * t)


def look(when):
    """How far along the year the plants are, each 0..1, by day of the year."""
    d = when.timetuple().tm_yday + when.hour / 24
    leaf_out, leaf_drop = _ramp(d, 90, 130), _ramp(d, 288, 325)
    if d < 200:
        crop = _ramp(d, 80, 160)  # seedlings by mid April, full grown in June
        litter = 1 - _ramp(d, 60, 100)  # last autumn's leaves, raked in spring
        dormant = 1 - _ramp(d, 85, 125)
    else:
        crop = 1 - 0.75 * _ramp(d, 305, 350) - 0.25 * _ramp(d, 350, 366)
        litter = _ramp(d, 285, 320)
        dormant = _ramp(d, 290, 340)
    return {
        "trees": leaf_out * (1 - leaf_drop),  # share of the tree leaves on the trees
        "young": 1 - _ramp(d, 125, 165),  # fresh spring green
        "autumn": _ramp(d, 262, 300) if d >= 200 else 0.0,
        "dormant": dormant,  # grass gone straw coloured
        "crop": crop,  # size of the bed plants
        "senesce": _ramp(d, 255, 315) if d >= 200 else 0.0,  # bed plants yellowing
        "flowers": _ramp(d, 135, 160) * (1 - _ramp(d, 255, 285)),
        "fruit": _ramp(d, 170, 200) * (1 - _ramp(d, 290, 305)),
        "litter": litter,  # fallen leaves under the trees
    }


SUMMER = {"trees": 1.0, "young": 0.0, "autumn": 0.0, "dormant": 0.0, "crop": 1.0, "senesce": 0.0,
          "flowers": 1.0, "fruit": 1.0, "litter": 0.0}
