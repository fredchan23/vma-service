"""Detector against committed ground truth, with tolerance taken from the measured tiers.

tests/data/tiers.json is written by scripts/measure-clips.sh. Exact clips are asserted at zero
tolerance, tolerant ones within tiers["tolerance_frames"]; a failing tier is itself a failure.
"""

import json
import sys
from pathlib import Path

import pytest

from app.detector import detect, frame_to_ms
from app.presets import PRESETS
from app.video import VideoReader

DATA = Path(__file__).resolve().parents[1] / "data"
sys.path.insert(0, str(DATA))

import expected as oracle  # noqa: E402

pytestmark = pytest.mark.clips

TIERS = json.loads((DATA / "tiers.json").read_text(encoding="utf-8"))
EXPECTED = json.loads((DATA / "expected.json").read_text(encoding="utf-8"))
MANIFEST = json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))["clips"]
CASES = [(name, level) for name in TIERS["clips"] for level in oracle.SENSITIVITIES]


@pytest.mark.req("REQ-DET-08")
def test_every_playable_clip_in_the_manifest_has_a_tier():
    playable = {name for name, info in MANIFEST.items() if "skipped" not in info}
    assert set(TIERS["clips"]) == playable


@pytest.mark.req("REQ-DET-08")
def test_no_clip_is_in_the_failing_tier():
    assert [n for n, c in TIERS["clips"].items() if c["tier"] == "failing"] == []


@pytest.mark.req("REQ-DET-02")
def test_frozen_presets_in_tiers_match_the_detector_presets():
    recorded = {k: (v["threshold"], v["min_area"]) for k, v in TIERS["presets"].items()}
    assert recorded == {k: (p.threshold, p.min_area) for k, p in PRESETS.items()}


@pytest.mark.req("REQ-DET-04")
@pytest.mark.parametrize(("name", "level"), CASES, ids=[f"{n}-{lv}" for n, lv in CASES])
def test_detector_events_match_expected_json_within_the_clips_tier(name, level):
    path = DATA / "clips" / name
    if not path.exists():
        pytest.skip(f"{name} not generated here (run scripts/gen-clips.sh)")
    tolerance = 0 if TIERS["clips"][name]["tier"] == "exact" else TIERS["tolerance_frames"]
    want = EXPECTED[name.split("__")[0]]["events"][level]

    preset = PRESETS[level]
    with VideoReader(path) as reader:
        events = detect(reader.frames(), threshold=preset.threshold, min_area=preset.min_area)
        fps = reader.fps

    assert len(events) == len(want)
    for got, exp in zip(events, want, strict=True):
        assert abs(got.start_frame - exp["start_frame"]) <= tolerance
        assert abs(got.end_frame - exp["end_frame"]) <= tolerance
        if tolerance == 0:
            assert frame_to_ms(got.start_frame, fps) == exp["start_ms"]
            assert frame_to_ms(got.end_frame, fps) == exp["end_ms"]
