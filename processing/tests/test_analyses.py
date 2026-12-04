import numpy as np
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
    FruitSize,
    LeafColour,
    Ripeness,
)
from aerobloom_processing.analyses.colour import _swatch
from aerobloom_processing.analyses.ripeness import stage_for
from aerobloom_processing.calibration import TAG_SIDE_MM
from aerobloom_processing.scene import Scene, distinct
from aerobloom_processing.segment import Detection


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
    def test_splits_the_leaves_into_bands_of_colour(self):
        image = blank()
        image[100:200, 100:400] = GREEN_LEAF  # three quarters of the plant
        image[100:200, 400:500] = YELLOW_LEAF  # one quarter
        plant = rectangle(image.shape, 100, 100, 400, 100)

        result = LeafColour().run(scene(image, {"plant": [plant]}))

        shares = {key: v for key, v in result.metrics.items() if v}
        assert sorted(shares.values()) == [25.0, 75.0]
        assert set(result.swatches) == set(shares)
        # Each band's swatch is the colour the leaves actually were
        colours = {s.colour for s in result.swatches.values()}
        assert colours == {_hex(GREEN_LEAF), _hex(YELLOW_LEAF)}
        names = {s.name for s in result.swatches.values()}
        assert any("green" in name for name in names)
        assert any("yellow" in name for name in names)

    def test_reports_every_band_in_the_same_order(self):
        result = LeafColour().run(
            scene(
                _filled(GREEN_LEAF),
                {"plant": [rectangle((400, 600), 100, 100, 400, 100)]},
            )
        )

        assert list(result.metrics) == [m.key for m in LeafColour().metrics()]
        assert sum(v or 0 for v in result.metrics.values()) == pytest.approx(100)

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

        assert len(with_fruit.swatches) == 2
        assert [s.colour for s in without.swatches.values()] == [_hex(GREEN_LEAF)]
        assert max(v or 0 for v in without.metrics.values()) == 100.0

    def test_no_plant(self):
        result = LeafColour().run(scene(blank(), {}))

        assert all(value is None for value in result.metrics.values())
        assert result.note


@pytest.mark.parametrize(
    ("bgr", "name"),
    [
        ((20, 76, 62), "olive green"),  # a healthy leaf under warm light
        ((79, 112, 140), "tan"),  # a dead leaf
        ((30, 58, 94), "brown"),
        ((3, 173, 212), "light yellow"),
        ((143, 63, 123), "purple"),  # purple basil
    ],
)
def test_colour_names(bgr: tuple[int, int, int], name: str):
    assert _swatch(np.array([bgr], float)).name == name


def _hex(bgr: tuple[int, int, int]) -> str:
    blue, green, red = bgr
    return f"#{red:02x}{green:02x}{blue:02x}"


def _filled(bgr: tuple[int, int, int]):
    image = blank()
    image[:] = bgr
    return image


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

    def test_grades_each_fruit_and_keeps_how_much_turned(self):
        image = blank()
        image[50:100, 50:100] = RED_FRUIT
        image[50:100, 200:225] = RED_FRUIT  # half turned
        image[50:100, 225:250] = GREEN_FRUIT
        image[150:200, 50:100] = GREEN_FRUIT
        fruit = [
            rectangle(image.shape, 50, 50, 50, 50),
            rectangle(image.shape, 200, 50, 50, 50),
            rectangle(image.shape, 50, 150, 50, 50),
        ]

        result = Ripeness("tomato", TOMATO_STAGES).run(
            growing(image, {"tomato": fruit})
        )

        graded = sorted((r.value, r.metric, r.grade) for r in result.regions)
        assert graded == [
            (0.0, "green", "green"),
            (50.0, "ripening", "pink"),
            (100.0, "ripe", "red"),
        ]

    def test_grades_are_described_with_their_stage(self):
        [green, ripening, ripe] = Ripeness("tomato", TOMATO_STAGES).metrics()

        assert [g.key for g in green.grades] == ["green", "breaker"]
        assert [g.key for g in ripening.grades] == ["turning", "pink"]
        assert [g.key for g in ripe.grades] == ["light_red", "red"]
        # Stages without finer grades, such as a strawberry's, describe none
        assert not Ripeness("strawberry", STRAWBERRY_STAGES).metrics()[0].grades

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

    def test_fruit_anywhere_ignores_a_stray_plant(self):
        # SAM 3 took the prop box's edge for a plant, well away from the tomato prop
        image = blank()
        image[200:250, 300:350] = RED_FRUIT
        found = {
            "plant": [rectangle(image.shape, 20, 20, 40, 40)],
            "tomato": [rectangle(image.shape, 300, 200, 50, 50)],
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


class TestDistinct:
    """One detection per tomato, however SAM 3 returned them."""

    @staticmethod
    def found(*rectangles: tuple[int, int, int, int]) -> list[Detection]:
        return [Detection(rectangle((400, 600), *r), 0.9) for r in rectangles]

    @staticmethod
    def sure(confidence: float, x: int, y: int, w: int, h: int) -> Detection:
        return Detection(rectangle((400, 600), x, y, w, h), confidence)

    def test_drops_a_mask_around_two_tomatoes(self):
        left, right = (100, 100, 50, 50), (150, 100, 50, 50)
        cluster = (100, 100, 100, 50)  # both, as one

        kept = distinct(self.found(left, cluster, right))

        assert len(kept) == 2
        assert all(each.mask.sum() == 2500 for each in kept)

    def test_keeps_the_tomato_not_a_piece_of_it(self):
        tomato, piece = (100, 100, 50, 50), (110, 110, 20, 20)

        [kept] = distinct(self.found(piece, tomato))

        assert kept.mask.sum() == 2500

    def test_the_same_tomato_twice_counts_once(self):
        assert len(distinct(self.found((100, 100, 50, 50), (100, 100, 50, 50)))) == 1

    def test_the_same_tomato_three_times_counts_once(self):
        tomato = (100, 100, 30, 30)

        assert len(distinct(self.found(tomato, tomato, tomato))) == 1
        # Near copies, a pixel or two apart, as SAM 3 returns them
        near = self.found((100, 100, 30, 30), (101, 100, 30, 30), (100, 101, 29, 30))
        assert len(distinct(near)) == 1

    def test_keeps_a_tomato_with_two_pieces_when_surer_of_it(self):
        tomato = self.sure(0.95, 100, 100, 30, 30)
        halves = [self.sure(0.6, 100, 100, 30, 15), self.sure(0.6, 100, 115, 30, 15)]

        [kept] = distinct([tomato, *halves])

        assert kept is tomato

    def test_drops_a_cluster_it_is_less_sure_of(self):
        cluster = self.sure(0.85, 100, 100, 100, 50)
        tomatoes = [
            self.sure(0.92, 100, 100, 50, 50),
            self.sure(0.92, 150, 100, 50, 50),
        ]

        assert distinct([cluster, *tomatoes]) == tomatoes

    def test_touching_tomatoes_both_count(self):
        assert len(distinct(self.found((100, 100, 50, 50), (150, 100, 50, 50)))) == 2

    def test_specks_inside_a_tomato_dont_make_it_a_cluster(self):
        tomato = (100, 100, 60, 60)
        specks = [(110, 110, 5, 5), (140, 140, 5, 5)]

        [kept] = distinct(self.found(tomato, *specks))

        assert kept.mask.sum() == 3600

    def test_ripeness_counts_a_cluster_once_per_tomato(self):
        image = blank()
        image[100:150, 100:200] = RED_FRUIT
        left = rectangle(image.shape, 100, 100, 50, 50)
        right = rectangle(image.shape, 150, 100, 50, 50)

        result = Ripeness("tomato", TOMATO_STAGES).run(
            growing(image, {"tomato": [left, left | right, right]})
        )

        assert result.metrics["ripe"] == 2


class TestFruitSize:
    def test_averages_each_fruits_diameter_against_the_tag(self):
        image = blank()
        place(image, tag(160), 20, 20)
        small = rectangle(image.shape, 300, 100, 40, 40)
        large = rectangle(image.shape, 400, 100, 80, 80)

        result = FruitSize("tomato").run(growing(image, {"tomato": [small, large]}))

        mm_per_px = TAG_SIDE_MM / 160
        diameter_cm = [
            2 * (px / 3.14159) ** 0.5 * mm_per_px / 10 for px in (1600, 6400)
        ]
        assert result.metrics["mean_diameter_cm"] == pytest.approx(
            sum(diameter_cm) / 2, abs=0.1
        )

    def test_a_tomato_found_twice_is_averaged_once(self):
        image = blank()
        place(image, tag(160), 20, 20)
        tomato = rectangle(image.shape, 300, 100, 60, 60)
        piece = rectangle(image.shape, 310, 110, 20, 20)

        once = FruitSize("tomato").run(growing(image, {"tomato": [tomato]}))
        twice = FruitSize("tomato").run(growing(image, {"tomato": [tomato, piece]}))

        assert twice.metrics == once.metrics

    def test_needs_a_tag(self):
        image = blank()
        fruit = rectangle(image.shape, 300, 100, 60, 60)

        result = FruitSize("tomato").run(growing(image, {"tomato": [fruit]}))

        assert result.metrics == {"mean_diameter_cm": None}
        assert result.note

    def test_no_fruit(self):
        image = blank()
        place(image, tag(160), 20, 20)

        result = FruitSize("tomato").run(growing(image, {}))

        assert result.metrics == {"mean_diameter_cm": None}
        assert "tomato" in (result.note or "")
