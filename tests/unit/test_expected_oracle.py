"""The oracle decides pass/fail for every detector test, so it gets its own tests first."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "data"))

import expected  # noqa: E402
from expected import Fraction, expected_events, frame_to_ms, load_clips  # noqa: E402


def clip(segments, frames=60, fps=25, **extra):
    return {"id": "t", "fps": fps, "frames": frames, "segments": segments, **extra}


def spans(events):
    return [(e.start_frame, e.end_frame) for e in events]


@pytest.mark.req("REQ-DET-04")
def test_moving_box_ends_one_frame_after_last_visible_frame():
    events = expected_events(clip([{"first": 10, "last": 29}]), "medium")
    assert spans(events) == [(10, 30)]


@pytest.mark.req("REQ-DET-04")
def test_box_visible_to_final_frame_ends_at_last_frame():
    events = expected_events(clip([{"first": 40, "last": 59}]), "medium")
    assert spans(events) == [(40, 59)]


@pytest.mark.req("REQ-DET-03")
def test_box_at_frame_zero_starts_at_frame_one():
    events = expected_events(clip([{"first": 0, "last": 19}]), "medium")
    assert spans(events) == [(1, 20)]


@pytest.mark.req("REQ-DET-05")
def test_gap_of_four_merges():
    segs = [{"first": 5, "last": 14}, {"first": 20, "last": 29}]  # runs 5-15, 20-30
    assert spans(expected_events(clip(segs), "medium")) == [(5, 30)]


@pytest.mark.req("REQ-DET-05")
def test_gap_of_five_does_not_merge():
    segs = [{"first": 5, "last": 14}, {"first": 21, "last": 29}]  # runs 5-15, 21-30
    assert spans(expected_events(clip(segs), "medium")) == [(5, 15), (21, 30)]


@pytest.mark.req("REQ-DET-05")
def test_one_frame_segments_are_valid_events():
    events = expected_events(clip([{"first": 10, "last": 30, "moving": False}]), "medium")
    assert spans(events) == [(10, 10), (31, 31)]


@pytest.mark.req("REQ-DET-05")
def test_short_stationary_box_merges_its_appearance_and_disappearance():
    events = expected_events(clip([{"first": 10, "last": 14, "moving": False}]), "medium")
    assert spans(events) == [(10, 15)]  # gap 15 - 10 - 1 = 4


@pytest.mark.req("REQ-DET-04")
def test_one_frame_visible_box_gives_two_motion_frames():
    assert spans(expected_events(clip([{"first": 20, "last": 20}]), "medium")) == [(20, 21)]


@pytest.mark.req("REQ-DET-04")
def test_clip_without_boxes_has_no_events():
    assert expected_events(clip([]), "high") == []


@pytest.mark.req("REQ-DET-02")
def test_undetectable_sensitivity_gives_no_events():
    c = clip([{"first": 10, "last": 29}], detectable=["high"])
    assert expected_events(c, "low") == []
    assert expected_events(c, "medium") == []
    assert spans(expected_events(c, "high")) == [(10, 30)]


@pytest.mark.req("REQ-DET-02")
def test_unknown_sensitivity_is_rejected():
    with pytest.raises(ValueError):
        expected_events(clip([]), "extreme")


@pytest.mark.req("REQ-DET-07")
@pytest.mark.parametrize(
    ("frame", "fps", "ms"),
    [
        (0, 25, 0),
        (10, 25, 400),
        (1, 24, 42),  # 41.667 rounds up
        (3, 24, 125),  # exactly 125
        (1, 60, 17),  # 16.667 rounds up
        (1, Fraction(30000, 1001), 33),  # 33.367
        (2, Fraction(30000, 1001), 67),  # 66.733
    ],
)
def test_ms_rounding_at_common_frame_rates(frame, fps, ms):
    assert frame_to_ms(frame, Fraction(fps)) == ms


@pytest.mark.req("REQ-DET-07")
def test_ms_rounds_half_up_not_to_even():
    # 1 frame at 16 fps is exactly 62.5 ms and 3 frames at 16 fps is 187.5 ms.
    assert frame_to_ms(1, Fraction(16)) == 63
    assert frame_to_ms(3, Fraction(16)) == 188


@pytest.mark.req("REQ-DET-07")
def test_events_carry_frame_timestamps_not_durations():
    event = expected_events(clip([{"first": 10, "last": 29}], fps=24), "medium")[0]
    assert (event.start_ms, event.end_ms) == (
        frame_to_ms(10, Fraction(24)),
        frame_to_ms(30, Fraction(24)),
    )
    assert event.start_ms == 417  # 416.667


@pytest.mark.req("REQ-DET-07")
def test_fps_accepts_fraction_strings_and_numbers():
    assert expected.parse_fps("30000/1001") == Fraction(30000, 1001)
    assert expected.parse_fps(24) == Fraction(24)
    assert expected.parse_fps(29.97) == Fraction(2997, 100)


@pytest.mark.req("REQ-DET-04")
def test_every_committed_clip_is_well_formed():
    clips = load_clips()
    assert len({c["id"] for c in clips}) == len(clips)
    for c in clips:
        for seg in c["segments"]:
            assert 0 <= seg["first"] <= seg["last"] < c["frames"], c["id"]
        assert expected_events(c, "high"), f"{c['id']} must yield events at high"
