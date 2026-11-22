import pytest
from synthetic import blank, scene

from aerobloom_processing.plants import OTHER, PLANT_TYPES, PlantType


def test_other_is_listed_for_plants_not_in_the_catalog():
    assert PLANT_TYPES[OTHER.key] is OTHER


@pytest.mark.parametrize("plant", PLANT_TYPES.values(), ids=lambda p: p.key)
def test_each_plant_runs_distinct_analyses(plant: PlantType):
    keys = [analysis.key for analysis in plant.analyses]
    assert len(keys) == len(set(keys))


@pytest.mark.parametrize("plant", PLANT_TYPES.values(), ids=lambda p: p.key)
def test_results_report_exactly_the_metrics_each_analysis_declares(plant: PlantType):
    photo = scene(blank(), {})
    for analysis in plant.analyses:
        declared = {metric.key for metric in analysis.metrics()}
        assert set(analysis.run(photo).metrics) == declared


def test_catalog_describes_itself_for_the_dashboard():
    info = PLANT_TYPES["tomato"].info()

    assert info.name == "Tomato"
    assert [a.key for a in info.analyses] == ["canopy_area", "leaf_colour", "ripeness"]
