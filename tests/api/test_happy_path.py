"""Black-box happy path: every committed clip, uploaded, processed and read back through the API.

The expected events come from tests/data/expected.json (written by the independent oracle).
Exact-tier (lossless) clips are asserted at zero tolerance, frames and ms; lossy clips within the
tolerance recorded in tests/data/tiers.json.
"""

import pytest
from helpers import (
    EXPECTED,
    assert_events_match,
    expected_events,
    happy_cases,
    tolerance_for,
)

CASES = happy_cases()
IDS = [f"{name}-{level}" for name, level in CASES]


@pytest.mark.req("REQ-API-03")
@pytest.mark.parametrize(("clip", "sensitivity"), CASES, ids=IDS)
def test_api_events_match_expected_json(run_clip, clip, sensitivity):
    result = run_clip(clip, sensitivity)

    assert result["job"]["status"] == "done", result["job"]
    assert_events_match(result["events"], expected_events(clip, sensitivity), tolerance_for(clip))


@pytest.mark.req("REQ-API-02")
@pytest.mark.parametrize(("clip", "sensitivity"), CASES, ids=IDS)
def test_job_metadata_matches_the_clip(run_clip, clip, sensitivity):
    job = run_clip(clip, sensitivity)["job"]
    clip_info = EXPECTED[clip.split("__")[0]]
    num, _, den = clip_info["fps"].partition("/")
    fps = float(num) / float(den or 1)

    assert job["status"] == "done"
    assert job["failure_code"] is None
    assert job["sensitivity"] == sensitivity
    assert (job["width"], job["height"]) == (clip_info["width"], clip_info["height"])
    assert job["frames_processed"] == clip_info["frames"]
    assert job["fps"] == pytest.approx(fps, abs=1e-3)
