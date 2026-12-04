import pytest
from synthetic import blank, scene

from aerobloom_processing.models import AnalysisResult, FrameMeta, FrameResult, Region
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
    assert [a.key for a in info.analyses] == [
        "canopy_area",
        "leaf_colour",
        "ripeness",
        "fruit_size",
    ]


@pytest.mark.parametrize(
    ("plant", "fruit"),
    [
        ("tomato", "tomato"),
        ("strawberry", "strawberry"),
        ("pepper", "pepper"),
        ("cucumber", "cucumber"),
        ("zucchini", "zucchini"),
        ("bean", "bean pod"),
        ("flower", "flower"),
    ],
)
def test_leaf_colour_leaves_out_what_isnt_leaves(plant: str, fruit: str):
    [leaf_colour] = [a for a in PLANT_TYPES[plant].analyses if a.key == "leaf_colour"]
    assert fruit in leaf_colour.exclude  # pyright: ignore[reportAttributeAccessIssue]


def photo_result(analyses: dict[str, AnalysisResult]) -> FrameResult:
    return FrameResult(
        meta=FrameMeta(source="photo.jpg"),
        width=600,
        height=400,
        plants=[],
        scale_mm_per_px=None,
        analyses=analyses,
    )


@pytest.mark.parametrize(
    ("ripe", "found"), [(1, True), (0, False)], ids=["a tomato", "no tomato"]
)
def test_found_fruit_reads_the_fruit_counts(ripe: int, found: bool):
    ripeness = AnalysisResult(
        version=2, metrics={"green": 0, "ripening": 0, "ripe": ripe}
    )

    assert (
        PLANT_TYPES["tomato"].found_fruit(photo_result({"ripeness": ripeness})) is found
    )


def test_found_fruit_ignores_outlines_from_other_analyses():
    # Leaf colour outlining something isn't fruit, and basil has no fruit analysis at all
    outlined = AnalysisResult(
        version=1,
        metrics={"hue_120": 50.0, "hue_090": 50.0},
        regions=[Region(metric="hue_090", outline=[[(0, 0), (9, 0), (9, 9)]])],
    )
    result = photo_result({"leaf_colour": outlined})

    assert not PLANT_TYPES["tomato"].found_fruit(result)
    assert not PLANT_TYPES["basil"].found_fruit(result)
