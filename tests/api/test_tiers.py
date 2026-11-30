"""Odd resolutions, odd frame rates and edge-of-clip cases through the API, against numbers worked
out by hand (not read from expected.json), so a mistake shared by the oracle and the detector
cannot hide.

Hand derivation: a box visible in frames a..b and moving every frame gives motion frames a..b+1
(frame a when it appears, b+1 when it vanishes; frame 0 never counts), and
ms = floor(frame * 1000 / fps + 0.5).
Lossless clips are asserted exactly, lossy clips within the tolerance recorded in tiers.json.
"""

import pytest
from helpers import TIERS, tolerance_for

# clip id -> (fps, [(start_frame, end_frame, start_ms, end_ms), ...]) at medium sensitivity
HAND = {
    # box 10..29 -> frames 10..30
    "single_box": (25.0, [(10, 30, 400, 1200)]),
    "odd_resolution": (25.0, [(10, 30, 400, 1200)]),
    "fps_24": (24.0, [(10, 30, 417, 1250)]),  # 416.67 -> 417, exactly 1250
    "fps_29_97": (30000 / 1001, [(10, 30, 334, 1001)]),  # 333.67 -> 334, 1001.0
    "fps_60": (60.0, [(10, 30, 167, 500)]),  # 166.67 -> 167, exactly 500
    # two boxes 5..14 and 20..29 -> runs 5..15 and 20..30; gap 20 - 15 - 1 = 4 merges
    "gap_exactly_4": (25.0, [(5, 30, 200, 1200)]),
    # runs 5..15 and 21..30; gap 21 - 15 - 1 = 5 does not merge
    "gap_exactly_5": (25.0, [(5, 15, 200, 600), (21, 30, 840, 1200)]),
    "gap_greater_than_4": (25.0, [(5, 15, 200, 600), (25, 35, 1000, 1400)]),
    # frame 0 never counts, so a box present from frame 0 starts the event at frame 1
    "box_at_frame_0": (25.0, [(1, 20, 40, 800)]),
    # the box is visible to the last frame (59), so the event ends there, not at 60
    "box_to_final_frame": (25.0, [(40, 59, 1600, 2360)]),
    # a one-frame visible box: appears at 20, vanishes at 21
    "one_frame_visible": (25.0, [(20, 21, 800, 840)]),
    # a stationary box changes pixels only when it appears and when it vanishes
    "stationary_box": (25.0, [(10, 10, 400, 400), (31, 31, 1240, 1240)]),
}


def clip_files(clip_id: str) -> list[str]:
    return [name for name in TIERS["clips"] if name.split("__")[0] == clip_id]


CASES = [(clip_id, name) for clip_id in HAND for name in clip_files(clip_id)]
IDS = [name for _, name in CASES]


@pytest.mark.req("REQ-DET-04")
@pytest.mark.parametrize(("clip_id", "name"), CASES, ids=IDS)
def test_events_match_the_hand_derived_values(run_clip, clip_id, name):
    _, expected = HAND[clip_id]
    result = run_clip(name, "medium")
    assert result["job"]["status"] == "done", result["job"]
    events = result["events"]
    tolerance = tolerance_for(name)

    assert len(events) == len(expected)
    for got, (start, end, start_ms, end_ms) in zip(events, expected, strict=True):
        assert abs(got["start_frame"] - start) <= tolerance
        assert abs(got["end_frame"] - end) <= tolerance
        if tolerance == 0:
            assert (got["start_ms"], got["end_ms"]) == (start_ms, end_ms)


@pytest.mark.req("REQ-DET-07")
@pytest.mark.parametrize(("clip_id", "name"), CASES, ids=IDS)
def test_stored_frame_rate_is_what_opencv_reports(run_clip, clip_id, name):
    fps, _ = HAND[clip_id]
    assert run_clip(name, "medium")["job"]["fps"] == pytest.approx(fps, abs=1e-3)


@pytest.mark.req("REQ-OPS-06")
@pytest.mark.parametrize("name", clip_files("odd_resolution"))
def test_odd_dimensions_are_stored_as_they_are(run_clip, name):
    job = run_clip(name, "medium")["job"]
    assert (job["width"], job["height"]) == (321, 241)


@pytest.mark.req("REQ-DET-02")
@pytest.mark.parametrize("name", clip_files("detected_at_high_only"))
def test_small_box_is_seen_only_at_high_sensitivity(run_clip, name):
    # 12x30 box moving 24 px per frame for frames 10..21 -> motion frames 10..22 at high only.
    assert run_clip(name, "low")["events"] == []
    assert run_clip(name, "medium")["events"] == []
    high = run_clip(name, "high")["events"]
    tolerance = tolerance_for(name)
    assert len(high) == 1
    assert abs(high[0]["start_frame"] - 10) <= tolerance
    assert abs(high[0]["end_frame"] - 22) <= tolerance


@pytest.mark.req("REQ-DET-08")
def test_lossy_clips_never_get_zero_tolerance():
    lossy = [n for n, info in TIERS["clips"].items() if not info["lossless"]]
    assert lossy
    assert all(tolerance_for(n) == TIERS["tolerance_frames"] > 0 for n in lossy)
