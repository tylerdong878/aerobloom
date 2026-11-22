import numpy as np
import pytest
from synthetic import PAPER_WHITE, blank, place, tag

from aerobloom_processing.calibration import TAG_SIDE_MM, calibrate


def test_no_tag_means_no_calibration():
    assert calibrate(blank()) is None


def test_scale_comes_from_the_tag_size():
    image = blank()
    place(image, tag(160), 50, 50)

    calibration = calibrate(image)

    assert calibration is not None
    assert calibration.mm_per_px == pytest.approx(TAG_SIDE_MM / 160, rel=0.02)


def test_the_largest_tag_sets_the_scale():
    image = blank()
    place(image, tag(80), 20, 20)
    place(image, tag(200), 300, 100)

    calibration = calibrate(image)

    assert calibration is not None
    assert calibration.mm_per_px == pytest.approx(TAG_SIDE_MM / 200, rel=0.02)


def test_white_margin_removes_a_colour_cast():
    image = blank()
    place(image, tag(160, white=PAPER_WHITE), 50, 50)
    warm = np.clip(image * np.array([0.7, 0.9, 1.1]), 0, 255).astype(np.uint8)

    calibration = calibrate(warm)

    assert calibration is not None
    margin = calibration.balance(warm)[55, 55].astype(float)  # inside the white margin
    assert margin.max() - margin.min() < 6  # grey again


def test_a_margin_that_isnt_white_gives_scale_but_no_white_reference():
    image = blank()
    # A leaf-green margin: bright enough to find the tag, far too coloured to be lighting
    patch = tag(160)
    patch[(patch == PAPER_WHITE).all(axis=2)] = (40, 200, 40)
    place(image, patch, 50, 50)

    calibration = calibrate(image)

    assert calibration is not None
    assert calibration.white_gains is None
    assert calibration.balance(image) is image


def test_an_overexposed_margin_isnt_trusted():
    image = blank()
    place(image, tag(160, white=255), 50, 50)
    warm = np.clip(image * np.array([0.7, 0.9, 1.1]), 0, 255).astype(np.uint8)

    calibration = calibrate(warm)

    assert calibration is not None
    assert calibration.white_gains is None
