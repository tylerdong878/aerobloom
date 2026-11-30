import pytest
from synthetic import (
    GLARE,
    GREEN_FRUIT,
    GREEN_LEAF,
    RED_FRUIT,
    WHITE_FRUIT,
    YELLOW_FRUIT,
    YELLOW_LEAF,
    FakeSegmenter,
    blank,
    growing,
    place,
    rectangle,
    scene,
    tag,
)

from aerobloom_processing.analyses import (
    PEPPER_STAGES,
    STRAWBERRY_STAGES,
    TOMATO_STAGES,
    YELLOW_TURNED_BELOW,
    CanopyArea,
    FruitCount,
    LeafColour,
    Ripeness,
)
from aerobloom_processing.analyses.ripeness import stage_for
from aerobloom_processing.calibration import TAG_SIDE_MM
from aerobloom_processing.scene import Scene


class TestCanopyArea:
    def test_measures_the_plant_against_the_tag(self):
        image = blank()
        place(image, tag(160), 20, 20)
        plant = rectangle(image.shape, 300, 100, 100, 50)  # 5000 px

        result = CanopyArea().run(scene(image, {"plant": [plant]}))

        mm_per_px = TAG_SIDE_MM / 160
        assert result.metrics["canopy_cm2"] == pytest.approx(
            5000 * mm_per_px**2 / 100, rel=0.05
        )

    def test_needs_a_tag(self):
        image = blank()
        plant = rectangle(image.shape, 300, 100, 100, 50)

        result = CanopyArea().run(scene(image, {"plant": [plant]}))

        assert result.metrics == {"canopy_cm2": None}
        assert result.note


class TestLeafColour:
    def test_splits_the_leaves_by_colour(self):
        image = blank()
        image[100:200, 100:400] = GREEN_LEAF  # three quarters of the plant
        image[100:200, 400:500] = YELLOW_LEAF  # one quarter
        plant = rectangle(image.shape, 100, 100, 400, 100)

        result = LeafColour().run(scene(image, {"plant": [plant]}))

        assert result.metrics == {
            "green_pct": 75.0,
            "yellow_pct": 25.0,
            "discoloured_pct": 0.0,
        }

    def test_leaves_out_what_it_is_told_to(self):
        image = blank()
        image[100:200, 100:500] = GREEN_LEAF
        image[120:180, 300:360] = RED_FRUIT
        plant = rectangle(image.shape, 100, 100, 400, 100)
        fruit = rectangle(image.shape, 300, 120, 60, 60)

        with_fruit = LeafColour().run(
            scene(image, {"plant": [plant], "tomato": [fruit]})
        )
        without = LeafColour(exclude=("tomato",)).run(
            scene(image, {"plant": [plant], "tomato": [fruit]})
        )

        assert with_fruit.metrics["discoloured_pct"] > 0
        assert without.metrics["green_pct"] == 100.0

    def test_no_plant(self):
        result = LeafColour().run(scene(blank(), {}))

        assert all(value is None for value in result.metrics.values())
        assert result.note


class TestRipeness:
    def test_counts_each_fruit_by_stage(self):
        image = blank()
        image[50:100, 50:100] = RED_FRUIT
        image[50:100, 200:250] = GREEN_FRUIT
        image[150:200, 50:100] = GREEN_FRUIT
        fruit = [
            rectangle(image.shape, 50, 50, 50, 50),
            rectangle(image.shape, 200, 50, 50, 50),
            rectangle(image.shape, 50, 150, 50, 50),
        ]

        result = Ripeness("tomato", TOMATO_STAGES).run(
            growing(image, {"tomato": fruit})
        )

        assert result.metrics == {"green": 2, "ripening": 0, "ripe": 1}
        assert sorted(r.metric for r in result.regions) == ["green", "green", "ripe"]

    def test_fruit_with_no_plant_counts_only_with_fruit_anywhere(self):
        # A demo prop: a tomato on soil, no plant
        image = blank()
        image[50:100, 50:100] = RED_FRUIT
        found = {"tomato": [rectangle(image.shape, 50, 50, 50, 50)]}
        ripeness = Ripeness("tomato", TOMATO_STAGES)

        normal = ripeness.run(scene(image, found))
        demo = ripeness.run(
            Scene(image, "plant", FakeSegmenter(found), fruit_anywhere=True)
        )

        assert normal.metrics == {"green": 0, "ripening": 0, "ripe": 0}
        assert demo.metrics == {"green": 0, "ripening": 0, "ripe": 1}

    def test_fruit_anywhere_still_keeps_to_plants_when_there_are_some(self):
        image = blank()
        image[50:100, 50:100] = RED_FRUIT
        image[50:100, 300:350] = RED_FRUIT
        found = {
            "plant": [rectangle(image.shape, 40, 40, 70, 70)],
            "tomato": [
                rectangle(image.shape, 50, 50, 50, 50),  # on the plant
                rectangle(image.shape, 300, 50, 50, 50),  # off it
            ],
        }

        result = Ripeness("tomato", TOMATO_STAGES).run(
            Scene(image, "plant", FakeSegmenter(found), fruit_anywhere=True)
        )

        assert result.metrics["ripe"] == 1

    def test_half_turned_fruit_is_ripening(self):
        image = blank()
        image[50:100, 50:75] = RED_FRUIT
        image[50:100, 75:100] = GREEN_FRUIT

        result = Ripeness("tomato", TOMATO_STAGES).run(
            growing(image, {"tomato": [rectangle(image.shape, 50, 50, 50, 50)]})
        )

        assert result.metrics["ripening"] == 1

    def test_no_fruit_is_zero_of_each_with_a_note(self):
        result = Ripeness("tomato", TOMATO_STAGES).run(growing(blank(), {}))

        assert set(result.metrics.values()) == {0}
        assert result.note

    @pytest.mark.parametrize(
        ("turned", "stage"),
        [
            (0, "green"),
            (10, "green"),
            (25, "ripening"),
            (60, "ripening"),
            (61, "ripe"),
            (100, "ripe"),
        ],
    )
    def test_stages_group_the_usda_chart(self, turned, stage):
        assert stage_for(turned, TOMATO_STAGES).key == stage

    @pytest.mark.parametrize(
        ("turned", "stage"),
        [(10, "green"), (60, "ripening"), (75, "ripening"), (80, "ripe")],
    )
    def test_a_strawberry_is_ripe_three_quarters_red(self, turned, stage):
        assert stage_for(turned, STRAWBERRY_STAGES).key == stage

    def test_a_white_strawberry_with_a_red_tip_isnt_ripe(self):
        image = blank()
        image[50:90, 50:100] = WHITE_FRUIT
        image[90:100, 50:100] = RED_FRUIT  # a fifth of it turned
        berry = {"strawberry": [rectangle(image.shape, 50, 50, 50, 50)]}

        judged_on_hue = Ripeness("strawberry", STRAWBERRY_STAGES).run(
            growing(image, berry)
        )
        white_counts = Ripeness("strawberry", STRAWBERRY_STAGES, pale_unripe=True).run(
            growing(image, berry)
        )

        assert judged_on_hue.metrics["ripe"] == 1  # the white is left out
        assert white_counts.metrics["ripening"] == 1

    def test_glare_on_a_ripe_strawberry_isnt_white_flesh(self):
        image = blank()
        image[50:100, 50:100] = RED_FRUIT
        image[50:70, 50:100] = GLARE  # two fifths of it
        berry = {"strawberry": [rectangle(image.shape, 50, 50, 50, 50)]}

        result = Ripeness("strawberry", STRAWBERRY_STAGES, pale_unripe=True).run(
            growing(image, berry)
        )

        assert result.metrics["ripe"] == 1

    def test_a_yellow_pepper_counts_as_coloured(self):
        image = blank()
        image[50:100, 50:100] = YELLOW_FRUIT
        pepper = [rectangle(image.shape, 50, 50, 50, 50)]

        as_tomato = Ripeness("pepper", PEPPER_STAGES).run(
            growing(image, {"pepper": pepper})
        )
        as_pepper = Ripeness(
            "pepper", PEPPER_STAGES, turned_below=YELLOW_TURNED_BELOW
        ).run(growing(image, {"pepper": pepper}))

        assert as_tomato.metrics["green"] == 1
        assert as_pepper.metrics["ripe"] == 1

    def test_only_fruit_on_a_plant_counts(self):
        image = blank()
        image[50:100, 50:100] = RED_FRUIT
        image[50:100, 400:450] = RED_FRUIT  # in a basket beside the plant
        found = {
            "plant": [rectangle(image.shape, 20, 20, 150, 150)],
            "tomato": [
                rectangle(image.shape, 50, 50, 50, 50),
                rectangle(image.shape, 400, 50, 50, 50),
            ],
        }

        result = Ripeness("tomato", TOMATO_STAGES).run(scene(image, found))

        assert result.metrics["ripe"] == 1

    def test_fruit_hanging_below_the_leaves_counts(self):
        # SAM 3 found the vine above but left the tomato and its stalk out of it, so the
        # tomato is wholly below the plant, a few pixels short of touching it
        image = blank()
        image[105:155, 100:150] = RED_FRUIT
        found = {
            "plant": [rectangle(image.shape, 80, 20, 90, 80)],  # down to y = 100
            "tomato": [rectangle(image.shape, 100, 105, 50, 50)],
        }

        result = Ripeness("tomato", TOMATO_STAGES).run(scene(image, found))

        assert result.metrics["ripe"] == 1

    def test_fruit_near_but_not_touching_a_plant_doesnt_count(self):
        # A tomato fallen on the soil, well below the leaves
        image = blank()
        image[200:250, 200:250] = RED_FRUIT
        found = {
            "plant": [rectangle(image.shape, 100, 20, 250, 60)],  # down to y = 80
            "tomato": [rectangle(image.shape, 200, 200, 50, 50)],
        }

        result = Ripeness("tomato", TOMATO_STAGES).run(scene(image, found))

        assert result.metrics["ripe"] == 0


class TestFruitCount:
    def test_counts_and_outlines_each_fruit(self):
        image = blank()
        found = [
            rectangle(image.shape, 50, 50, 40, 80),
            rectangle(image.shape, 200, 50, 40, 80),
        ]

        result = FruitCount("cucumber", "Cucumbers").run(
            growing(image, {"cucumber": found})
        )

        assert result.metrics == {"fruit": 2}
        assert [r.metric for r in result.regions] == ["fruit", "fruit"]
        assert result.note is None

    def test_specks_arent_fruit(self):
        image = blank()
        found = [
            rectangle(image.shape, 50, 50, 40, 80),
            rectangle(image.shape, 200, 50, 5, 5),
        ]

        result = FruitCount("cucumber", "Cucumbers").run(
            growing(image, {"cucumber": found})
        )

        assert result.metrics == {"fruit": 1}

    def test_none_found_is_zero_with_a_note(self):
        result = FruitCount("cucumber", "Cucumbers").run(growing(blank(), {}))

        assert result.metrics == {"fruit": 0}
        assert result.note

    def test_says_what_it_counts(self):
        [metric] = FruitCount("bean pod", "Pods").metrics()

        assert metric.label == "Pods"


def test_analyses_share_one_sam_pass_per_prompt():
    segmenter = FakeSegmenter({"plant": [], "tomato": []})
    shared = Scene(blank(), "plant", segmenter)

    LeafColour(exclude=("tomato",)).run(shared)
    Ripeness("tomato", TOMATO_STAGES).run(shared)

    assert sorted(segmenter.calls) == ["plant", "tomato"]
