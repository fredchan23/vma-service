"""The committed clips, expected.json and manifest must agree with the oracle and the rules."""

import json
import sys
from pathlib import Path

import pytest

DATA = Path(__file__).resolve().parents[1] / "data"
sys.path.insert(0, str(DATA))

import expected  # noqa: E402
import generate_clips  # noqa: E402

CLIPS = expected.load_clips()
EXPECTED_JSON = json.loads((DATA / "expected.json").read_text(encoding="utf-8"))
MANIFEST = json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))

# Spec rules: clips start and end with an empty frame, except where the case is the point.
STARTS_WITH_BOX = {"box_at_frame_0"}
ENDS_WITH_BOX = {"box_to_final_frame"}


@pytest.mark.req("REQ-DET-04")
@pytest.mark.parametrize("clip", CLIPS, ids=lambda c: c["id"])
def test_expected_json_agrees_with_oracle(clip):
    entry = EXPECTED_JSON[clip["id"]]
    for level in expected.SENSITIVITIES:
        oracle = [vars(e) for e in expected.expected_events(clip, level)]
        assert entry["events"][level] == oracle


@pytest.mark.req("REQ-DET-02")
@pytest.mark.parametrize("clip", CLIPS, ids=lambda c: c["id"])
def test_box_size_and_speed_clear_min_area_for_intended_sensitivities(clip):
    assert expected.geometry_problems(clip) == []


@pytest.mark.req("REQ-DET-04")
@pytest.mark.parametrize("clip", CLIPS, ids=lambda c: c["id"])
def test_clips_start_and_end_empty_unless_the_case_needs_otherwise(clip):
    first = min(s["first"] for s in clip["segments"])
    last = max(s["last"] for s in clip["segments"])
    assert (first == 0) == (clip["id"] in STARTS_WITH_BOX)
    assert (last == clip["frames"] - 1) == (clip["id"] in ENDS_WITH_BOX)


@pytest.mark.req("REQ-DET-04")
def test_every_clip_has_every_codec_in_manifest_decoding_all_frames():
    by_id = {c["id"]: c for c in CLIPS}
    for name, info in MANIFEST["clips"].items():
        if "skipped" in info:
            clip_id = name.split("__")[0]
            assert by_id[clip_id]["width"] % 2 or by_id[clip_id]["height"] % 2, name
            continue
        assert info["decoded_frames"] == by_id[name.split("__")[0]]["frames"], name
    assert len(MANIFEST["clips"]) == len(generate_clips.CODECS) * len(CLIPS)
    assert MANIFEST["ffmpeg"].startswith("ffmpeg version")


@pytest.mark.req("REQ-DET-02")
def test_geometry_check_flags_a_box_too_small_for_its_claimed_sensitivity():
    clip = {**CLIPS[0], "box": {"w": 10, "h": 10, "speed": 5}}
    assert any(p.startswith("low") for p in expected.geometry_problems(clip))


@pytest.mark.req("REQ-DET-02")
def test_geometry_check_flags_a_box_too_big_for_a_high_only_clip():
    clip = {**CLIPS[0], "detectable": ["high"]}
    assert any(p.startswith("medium") for p in expected.geometry_problems(clip))
