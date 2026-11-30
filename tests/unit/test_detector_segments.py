"""Detector segments, merging, bbox and timestamps (REQ-DET-04..07).

Two layers: build_events on hand-made FrameMotion lists (pure logic), and detect() on the
rendered synthetic clips compared with the independent oracle.
"""

import sys
from fractions import Fraction
from pathlib import Path

import pytest

from app.detector import Event, FrameMotion, build_events, detect, frame_to_ms, union_bbox
from app.presets import PRESETS

DATA = Path(__file__).resolve().parents[1] / "data"
sys.path.insert(0, str(DATA))

import expected  # noqa: E402
import generate_clips  # noqa: E402

BOX = (10, 20, 30, 40)


def motion(*indexes: int, box=BOX) -> list[FrameMotion]:
    """FrameMotion list for frames 0..max, with motion (one box) on the given indexes."""
    return [
        FrameMotion(i, (box,) if i in indexes else ()) for i in range(max(indexes, default=0) + 1)
    ]


def spans(events: list[Event]) -> list[tuple[int, int]]:
    return [(e.start_frame, e.end_frame) for e in events]


# ----------------------------------------------------------------------------- REQ-DET-04


@pytest.mark.req("REQ-DET-04")
def test_run_of_consecutive_motion_frames_is_one_event_with_inclusive_bounds():
    assert spans(build_events(motion(10, 11, 12, 13))) == [(10, 13)]


@pytest.mark.req("REQ-DET-04")
def test_no_motion_gives_no_events():
    assert build_events([]) == []
    assert build_events([FrameMotion(i) for i in range(5)]) == []


# ----------------------------------------------------------------------------- REQ-DET-05


@pytest.mark.req("REQ-DET-05")
@pytest.mark.parametrize(
    ("second_start", "merged"),
    [(15, True), (19, True), (20, False), (21, False)],  # first run ends at 14: gap 0, 4, 5, 6
)
def test_runs_merge_only_when_gap_is_at_most_four(second_start, merged):
    events = build_events(motion(10, 11, 12, 13, 14, second_start, second_start + 1))
    expected_spans = (
        [(10, second_start + 1)] if merged else [(10, 14), (second_start, second_start + 1)]
    )
    assert spans(events) == expected_spans


@pytest.mark.req("REQ-DET-05")
def test_gap_is_counted_in_frames_between_not_frame_numbers_apart():
    # Frames 10 and 15 leave four empty frames (11..14): merges. 10 and 16 leave five: does not.
    assert spans(build_events(motion(10, 15))) == [(10, 15)]
    assert spans(build_events(motion(10, 16))) == [(10, 10), (16, 16)]


@pytest.mark.req("REQ-DET-05")
def test_one_frame_segment_is_a_valid_event():
    assert spans(build_events(motion(30))) == [(30, 30)]
    assert spans(build_events(motion(10, 30))) == [(10, 10), (30, 30)]


@pytest.mark.req("REQ-DET-05")
def test_chain_of_small_gaps_merges_into_one_event():
    assert spans(build_events(motion(10, 14, 18, 22))) == [(10, 22)]


@pytest.mark.req("REQ-DET-05")
def test_merge_gap_is_a_parameter_defaulting_to_four():
    assert spans(build_events(motion(10, 20), merge_gap=9)) == [(10, 20)]
    assert spans(build_events(motion(10, 20), merge_gap=8)) == [(10, 10), (20, 20)]


# ----------------------------------------------------------------------------- REQ-DET-06


@pytest.mark.req("REQ-DET-06")
def test_union_bbox_covers_all_boxes():
    assert union_bbox([(10, 20, 30, 40), (50, 5, 10, 10)]) == (10, 5, 50, 55)
    assert union_bbox([(7, 8, 9, 10)]) == (7, 8, 9, 10)


@pytest.mark.req("REQ-DET-06")
def test_event_bbox_is_union_of_every_contour_of_every_motion_frame_in_merged_segment():
    frames = [
        FrameMotion(10, ((0, 0, 10, 10), (100, 100, 10, 10))),  # two contours in one frame
        FrameMotion(11, ()),
        FrameMotion(12, ((200, 50, 20, 20),)),  # gap of 1 frame: merged
    ]
    (event,) = build_events(frames)
    assert event.bbox == (0, 0, 220, 110)


@pytest.mark.req("REQ-DET-06")
def test_separate_events_keep_separate_bboxes():
    frames = motion(10, box=(0, 0, 10, 10)) + [FrameMotion(i) for i in range(11, 20)]
    frames += [FrameMotion(20, ((100, 100, 5, 5),))]
    first, second = build_events(frames)
    assert first.bbox == (0, 0, 10, 10)
    assert second.bbox == (100, 100, 5, 5)


# ----------------------------------------------------------------------------- REQ-DET-07


@pytest.mark.req("REQ-DET-07")
@pytest.mark.parametrize(
    ("frame", "fps", "ms"),
    [(0, 25, 0), (10, 25, 400), (1, 24, 42), (3, 24, 125), (1, 60, 17), (1, 16, 63), (3, 16, 188)],
)
def test_frame_to_ms_rounds_half_up(frame, fps, ms):
    assert frame_to_ms(frame, fps) == ms


@pytest.mark.req("REQ-DET-07")
@pytest.mark.parametrize("fps", [24, 25, 30, 48, 50, 60, 16, 12.5, 30000 / 1001, 60000 / 1001])
def test_frame_to_ms_matches_exact_arithmetic_for_thousands_of_frames(fps):
    exact_fps = Fraction(fps).limit_denominator(1001)
    mismatches = [
        f for f in range(3000) if frame_to_ms(f, fps) != expected.frame_to_ms(f, exact_fps)
    ]
    assert mismatches == []


@pytest.mark.req("REQ-DET-07")
def test_tie_at_ntsc_24_follows_the_double_opencv_reports():
    # Frame 12 at 24000/1001 fps is exactly 500.5 ms, which would round up to 501. The spec
    # computes from the fps double OpenCV reports, and that double gives 500.49999999999994.
    assert frame_to_ms(12, 24000 / 1001) == 500


@pytest.mark.req("REQ-DET-07")
def test_timestamp_is_of_the_frame_not_a_duration():
    # The event starts at frame 10 of a 25 fps clip: 400 ms from the start, not its length.
    (event,) = build_events(motion(10, 11, 12))
    assert frame_to_ms(event.start_frame, 25) == 400
    assert frame_to_ms(event.end_frame, 25) == 480


# ----------------------------------------------------------------------------- end to end


CLIP_CASES = [(c, level) for c in expected.load_clips() for level in expected.SENSITIVITIES]


@pytest.mark.req("REQ-DET-04")
@pytest.mark.parametrize(
    ("clip", "level"), CLIP_CASES, ids=lambda v: v if isinstance(v, str) else v["id"]
)
def test_detect_on_rendered_clip_matches_the_oracle(clip, level):
    preset = PRESETS[level]
    events = detect(
        generate_clips.render_frames(clip), threshold=preset.threshold, min_area=preset.min_area
    )
    want = expected.expected_events(clip, level)
    assert spans(events) == [(e.start_frame, e.end_frame) for e in want]
    fps = float(expected.parse_fps(clip["fps"]))
    assert [(frame_to_ms(e.start_frame, fps), frame_to_ms(e.end_frame, fps)) for e in events] == [
        (e.start_ms, e.end_ms) for e in want
    ]


@pytest.mark.req("REQ-DET-06")
def test_merged_event_bbox_on_rendered_clip_wraps_the_box_path_and_not_the_gap():
    clip = next(c for c in expected.load_clips() if c["id"] == "gap_exactly_4")
    preset = PRESETS["medium"]
    (event,) = detect(
        generate_clips.render_frames(clip), threshold=preset.threshold, min_area=preset.min_area
    )
    box = clip["box"]
    x_end = expected.BOX_X0 + box["speed"] * 9 + box["w"]  # second segment: 9 steps from first
    x, y, w, h = event.bbox
    slack = 8  # blur and dilation can grow a contour a few pixels
    top = (clip["height"] - box["h"]) // 2
    assert expected.BOX_X0 - slack <= x <= expected.BOX_X0
    assert x + w >= x_end - box["speed"] and x + w <= x_end + slack  # leading edge, last frame
    assert top - slack <= y <= top
    assert y + h >= top + box["h"] and y + h <= top + box["h"] + slack
