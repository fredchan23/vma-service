"""The committed bad-input and boundary files behave as their manifest documents (task 3.1).

These files feed the upload-validation and truncation tests, so they are checked first: if a
file stopped behaving as documented, the later failures would be misleading.
"""

import json
import sys
from pathlib import Path

import pytest

DATA = Path(__file__).resolve().parents[1] / "data"
sys.path.insert(0, str(DATA))

import generate_bad_inputs as bad  # noqa: E402
import generate_clips  # noqa: E402

pytestmark = pytest.mark.clips

BAD_DIR = DATA / "bad"
MANIFEST = json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))["bad_inputs"]
NAMES = sorted(MANIFEST)

KINDS = {"empty", "not_a_video", "invalid", "truncated", "unsupported", "over_limit", "ok_boundary"}


@pytest.mark.req("REQ-ERR-02")
def test_manifest_and_directory_list_the_same_files():
    on_disk = {p.name for p in BAD_DIR.iterdir() if p.is_file()}
    assert on_disk == set(MANIFEST)


@pytest.mark.req("REQ-ERR-02")
def test_every_kind_the_error_table_needs_is_covered():
    assert {v["kind"] for v in MANIFEST.values()} == KINDS


@pytest.mark.req("REQ-ERR-02")
@pytest.mark.parametrize("name", NAMES)
def test_committed_bytes_match_the_manifest(name):
    path = BAD_DIR / name
    assert path.stat().st_size == MANIFEST[name]["bytes"]
    assert generate_clips.sha256(path) == MANIFEST[name]["sha256"]


@pytest.mark.req("REQ-ERR-02")
@pytest.mark.parametrize("name", NAMES)
def test_file_behaves_as_its_documented_kind_on_this_machine(name):
    """Measure with OpenCV here (not in the container) and apply the generator's own check."""
    entry = MANIFEST[name]
    info = bad.measure(BAD_DIR / name)
    if entry["kind"] in ("empty", "not_a_video"):
        assert not info["opens"]
        assert info["container"] == "unknown"
    else:
        bad.check(entry["kind"], name, info)


@pytest.mark.req("REQ-ERR-02")
@pytest.mark.parametrize("name", NAMES)
def test_stable_measurements_agree_between_container_and_host(name):
    recorded, now = MANIFEST[name]["measured"], bad.measure(BAD_DIR / name)
    # corrupt_header.avi reports a garbage frame count, which is not a stable value to compare.
    keys = [k for k in recorded if k != "frame_count" or recorded[k] > 0]
    assert {k: now.get(k) for k in keys} == {k: recorded[k] for k in keys}


@pytest.mark.req("REQ-ERR-06")
@pytest.mark.parametrize("name", ["truncated.mp4", "truncated.avi"])
def test_truncated_files_have_a_valid_header_but_fewer_frames_than_claimed(name):
    measured = bad.measure(BAD_DIR / name)
    assert measured["opens"]
    assert measured["container"] in ("mp4", "avi")
    assert 0 < measured["frames_read"] < measured["frame_count"] == 60


@pytest.mark.req("REQ-ERR-10")
def test_boundary_files_sit_exactly_on_the_limits():
    m = {n: MANIFEST[n]["measured"] for n in NAMES}
    assert (m["ok_1920x1080.mp4"]["width"], m["ok_1920x1080.mp4"]["height"]) == (1920, 1080)
    assert (m["ok_portrait_1080x1920.mp4"]["width"], m["ok_portrait_1080x1920.mp4"]["height"]) == (
        1080,
        1920,
    )
    assert m["ok_60s.avi"]["frame_count"] / m["ok_60s.avi"]["fps"] == 60
    assert m["over_61s.avi"]["frame_count"] / m["over_61s.avi"]["fps"] == 61
    assert m["over_60_5s.avi"]["frame_count"] / m["over_60_5s.avi"]["fps"] == 60.5
