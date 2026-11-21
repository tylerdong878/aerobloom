import sys
from datetime import datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[5] / "sim" / "src"))

from sim import seasons, world  # noqa: E402
from sim.caretaker import Garden  # noqa: E402

START = datetime(2026, 7, 1, 8).astimezone()


def garden(**kwargs):
    return Garden(start=START, **kwargs)


def test_controls_are_checked():
    g = garden()
    g.set(speed=1440, weather="rainy", temp_offset_c=-3)
    state = g.state()
    assert (state["speed"], state["weather"], state["temp_offset_c"]) == (1440, "rainy", -3.0)
    for bad in ({"speed": -1}, {"weather": "hail"}, {"temp_offset_c": 40}):
        with pytest.raises(ValueError):
            g.set(**bad)
    assert g.state()["weather"] == "rainy", "a refused change leaves the garden alone"


def test_jumps():
    g = garden()
    assert g.jump("winter").month == 1 and g.state()["season"] == "winter"
    assert g.state()["snow_cm"] > 0, "winter starts with snow on the ground"
    assert g.jump("summer").month == 7 and g.state()["snow_cm"] == 0
    before = g.clock
    assert (g.jump("+3h") - before).total_seconds() == 3 * 3600
    for bad in ("monsoon", "+0h", "+xh", "3h"):
        with pytest.raises(ValueError):
            g.jump(bad)


def test_cold_rain_is_snow_and_warm_sun_melts_it():
    g = garden(weather="rainy", temp_offset_c=-12)
    g.jump("winter")
    g.snow_cm = 0.0
    g._advance(6)
    assert g.state()["snowing"] and g.snow_cm > 1
    g.set(weather="heatwave", temp_offset_c=15)
    g._advance(48)
    assert g.snow_cm == 0 and not g.state()["snowing"]


def test_rain_wets_the_ground_and_it_dries():
    g = garden(weather="rainy")
    g._advance(6)
    assert g.state()["raining"] and g.wetness > 0.5
    moist = [b.moisture for b in g.beds]
    g.set(weather="drought")
    g._advance(72)
    assert g.wetness == 0
    assert all(b.moisture < m for b, m in zip(g.beds, moist)), "the beds dry out too"


def test_state_has_what_the_renderer_and_dashboard_need():
    state = garden().state()
    for key in ("sim_time", "season", "cloud_cover", "precipitation_mm_h", "snow_cm", "wetness",
                "sun_elevation_deg", "bed_moisture_pct", "speed", "weather", "temp_offset_c"):
        assert key in state
    assert len(state["bed_moisture_pct"]) == len(world.BEDS)


def test_the_year_of_a_garden():
    summer, autumn, winter, spring = (seasons.look(START.replace(month=m, day=15))
                                      for m in (7, 10, 1, 4))
    assert summer == pytest.approx(seasons.SUMMER, abs=0.05)
    assert winter["trees"] == 0 and winter["crop"] == 0 and winter["dormant"] == 1
    assert autumn["autumn"] > 0.5 and 0 < autumn["trees"] < 1
    assert 0 < spring["crop"] < 0.5 and spring["young"] == 1


def test_sun():
    noon_summer = seasons.sun_position(START.replace(month=6, day=21, hour=12, minute=30))
    assert noon_summer[0] == pytest.approx(90 - 42.4 + 23.44, abs=0.5)
    assert noon_summer[1] == pytest.approx(180, abs=1), "due south at noon"
    morning = seasons.sun_position(START.replace(hour=8))
    assert 0 < morning[0] < 40 and 45 < morning[1] < 135, "low in the east"
    assert seasons.sun_position(START.replace(hour=1))[0] < 0


def test_season_kinds_leave_the_garden_layout_alone():
    assert len(world.GROUPS) == len(world.PARTS)
    crops = [(bed, root) for kind, bed, root in world.GROUPS if kind == world.KINDS["crop"]]
    assert crops and all(0 <= bed < len(world.BEDS) and root for bed, root in crops)
    # tree limbs are thinner than a collider, so the drone flies as before
    limbs = [p for p in world.PARTS if p[5] == "bark" and p[6]]
    assert limbs and all(min(p[2][:2]) < 0.05 for p in limbs)
