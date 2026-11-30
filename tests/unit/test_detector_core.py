"""Detector core on NumPy frames: threshold, min area, frame 0, presets (REQ-DET-01/02/03)."""

import cv2
import numpy as np
import pytest

from app.detector import difference_mask, motion_frames, significant_boxes
from app.presets import PRESETS, get_preset

H, W = 240, 320
BACKGROUND = 100


def flat(value: int = BACKGROUND) -> np.ndarray:
    return np.full((H, W), value, dtype=np.uint8)


def with_block(x: int, y: int, w: int, h: int, delta: int) -> np.ndarray:
    frame = flat()
    frame[y : y + h, x : x + w] = BACKGROUND + delta
    return frame


def rect_mask(width: int, height: int, x: int = 10, y: int = 10) -> np.ndarray:
    mask = np.zeros((H, W), dtype=np.uint8)
    mask[y : y + height, x : x + width] = 255
    return mask


def flags(frames, threshold=25, min_area=800) -> list[bool]:
    return [m.is_motion for m in motion_frames(frames, threshold=threshold, min_area=min_area)]


# ----------------------------------------------------------------------------- REQ-DET-03


@pytest.mark.req("REQ-DET-03")
def test_frame_zero_is_never_a_motion_frame_even_if_it_contains_an_object():
    frames = [with_block(50, 50, 80, 80, 120)] * 2
    assert flags(frames) == [False, False]


@pytest.mark.req("REQ-DET-03")
def test_frame_i_is_compared_with_frame_i_minus_1_not_with_frame_0():
    still, moved = flat(), with_block(50, 50, 80, 80, 120)
    # Frame 1 differs from frame 0; frame 2 equals frame 1, so it must not be flagged.
    assert flags([still, moved, moved, moved]) == [False, True, False, False]


@pytest.mark.req("REQ-DET-03")
def test_one_result_per_frame_with_sequential_indexes():
    result = list(motion_frames([flat()] * 5, threshold=25, min_area=800))
    assert [m.index for m in result] == [0, 1, 2, 3, 4]


@pytest.mark.req("REQ-DET-03")
def test_empty_and_single_frame_inputs_produce_no_motion():
    assert flags([]) == []
    assert flags([flat()]) == [False]


# ----------------------------------------------------------------------------- REQ-DET-01


@pytest.mark.req("REQ-DET-01")
def test_identical_frames_have_no_motion():
    assert flags([flat(), flat(), flat()]) == [False, False, False]


@pytest.mark.req("REQ-DET-01")
def test_large_changed_block_is_motion_with_a_bbox_around_it():
    frames = [flat(), with_block(50, 60, 80, 70, 120)]
    result = list(motion_frames(frames, threshold=25, min_area=800))
    assert result[1].is_motion
    ((x, y, w, h),) = result[1].boxes
    assert x <= 50 and y <= 60 and x + w >= 130 and y + h >= 130  # dilation may enlarge it
    assert w <= 80 + 20 and h <= 70 + 20


@pytest.mark.req("REQ-DET-01")
def test_bgr_frames_are_converted_to_grayscale():
    gray = [flat(), with_block(50, 50, 80, 80, 120)]
    bgr = [cv2.cvtColor(f, cv2.COLOR_GRAY2BGR) for f in gray]
    assert flags(bgr) == flags(gray) == [False, True]


@pytest.mark.req("REQ-DET-01")
def test_small_noise_below_threshold_is_ignored():
    # Pseudo-random +/-5 speckle from integer arithmetic (numpy.random is blocked by some
    # Windows application-control policies, and the test must run everywhere).
    cells = np.arange(H * W, dtype=np.int64).reshape(H, W)
    noisy = []
    for seed in range(4):
        speckle = (cells * 2654435761 + seed * 40503) % 11 - 5
        noisy.append(np.clip(flat().astype(np.int64) + speckle, 0, 255).astype(np.uint8))
    assert flags(noisy, threshold=25) == [False] * 4


@pytest.mark.req("REQ-DET-01")
def test_detection_is_deterministic():
    frames = [flat(), with_block(50, 50, 80, 80, 120), with_block(60, 50, 80, 80, 120)]
    first = list(motion_frames(frames, threshold=25, min_area=800))
    second = list(motion_frames(frames, threshold=25, min_area=800))
    assert first == second


@pytest.mark.req("REQ-DET-01")
def test_difference_mask_is_binary():
    mask = difference_mask(flat(), with_block(40, 40, 100, 100, 100), 25)
    assert set(np.unique(mask)) <= {0, 255}


# ----------------------------------------------------------------------------- REQ-DET-02


@pytest.mark.req("REQ-DET-02")
@pytest.mark.parametrize("threshold", [15, 25, 40])
def test_difference_equal_to_threshold_is_not_motion_but_one_more_is(threshold):
    at = [flat(), with_block(40, 40, 100, 100, threshold)]
    above = [flat(), with_block(40, 40, 100, 100, threshold + 1)]
    assert flags(at, threshold=threshold, min_area=100) == [False, False]
    assert flags(above, threshold=threshold, min_area=100) == [False, True]


@pytest.mark.req("REQ-DET-02")
@pytest.mark.parametrize("min_area", [300, 800, 2000])
def test_contour_area_equal_to_min_area_is_motion_but_one_less_is_not(min_area):
    # A filled w x h rectangle has contour area (w - 1) * (h - 1).
    height = 21
    width = min_area // (height - 1) + 1
    exact = (width - 1) * (height - 1)
    mask = rect_mask(width, height)
    assert significant_boxes(mask, exact) != ()
    assert significant_boxes(mask, exact + 1) == ()


@pytest.mark.req("REQ-DET-02")
def test_areas_of_separate_contours_are_not_summed():
    mask = rect_mask(31, 31, x=10) | rect_mask(31, 31, x=100)  # contour area 900 each
    assert significant_boxes(mask, 1000) == ()
    assert len(significant_boxes(mask, 900)) == 2


@pytest.mark.req("REQ-DET-02")
def test_small_object_is_missed_at_medium_but_seen_at_high():
    small = [flat(), with_block(50, 50, 18, 18, 120)]  # a few hundred px after dilation
    assert flags(small, **vars(get_preset("medium"))) == [False, False]
    assert flags(small, **vars(get_preset("high"))) == [False, True]


@pytest.mark.req("REQ-DET-02")
def test_presets_match_the_spec():
    assert {k: (p.threshold, p.min_area) for k, p in PRESETS.items()} == {
        "low": (40, 2000),
        "medium": (25, 800),
        "high": (15, 300),
    }


@pytest.mark.req("REQ-DET-02")
def test_unknown_preset_name_is_rejected():
    with pytest.raises(ValueError, match="unknown sensitivity"):
        get_preset("extreme")
