"""Truncated video (REQ-ERR-06): a valid header over a broken tail fails the job, stores nothing.

The committed truncated files still contain motion before the cut, so a runner that posted the
events it had found so far would leave partial events behind; these tests would catch that.
"""

import json

import pytest
from helpers import CLIPS_DIR, REPO_ROOT, upload, wait_for_job

from app.detector import detect
from app.presets import get_preset
from app.video import VideoReader

BAD = REPO_ROOT / "tests" / "data" / "bad"
TRUNCATED = ["truncated.mp4", "truncated.avi"]


def events_in_readable_part(path) -> list:
    """What the detector would report if it trusted the frames it could decode."""
    preset = get_preset("high")
    with VideoReader(path) as reader:
        return detect(reader.frames(), threshold=preset.threshold, min_area=preset.min_area)


def stored_events(store, job_id: str) -> list:
    return store.get("/v1/events", params={"job_id": job_id, "limit": 500}).json()["events"]


@pytest.mark.req("REQ-ERR-06")
def test_truncated_avi_has_motion_before_the_cut():
    """Precondition: otherwise 'no events stored' would hold even for a runner that leaks them.

    (The truncated MP4 is cut after two frames, before any motion starts, so only the AVI
    can show a partial event.)
    """
    assert events_in_readable_part(BAD / "truncated.avi"), "no motion before the truncation point"


@pytest.mark.req("REQ-ERR-06")
@pytest.mark.parametrize("name", TRUNCATED)
def test_truncated_upload_is_accepted_then_fails_with_decode_error(analytics, name):
    response = upload(analytics, name, content=(BAD / name).read_bytes(), sensitivity="high")
    assert response.status_code == 202, response.text

    job = wait_for_job(analytics, response.json()["job_id"])

    assert job["status"] == "failed"
    assert job["failure_code"] == "DECODE_ERROR"
    assert job["frames_processed"] < 60
    assert job["fps"] == pytest.approx(25.0)  # the header was readable
    assert (job["width"], job["height"]) == (320, 240)


@pytest.mark.req("REQ-ERR-06")
@pytest.mark.parametrize("name", TRUNCATED)
def test_truncated_job_stores_no_events_and_exposes_none(analytics, store, name):
    job_id = upload(analytics, name, content=(BAD / name).read_bytes(), sensitivity="high").json()[
        "job_id"
    ]
    wait_for_job(analytics, job_id)

    assert stored_events(store, job_id) == []
    response = analytics.get(f"/v1/jobs/{job_id}/events")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "JOB_NOT_DONE"


@pytest.mark.req("REQ-ERR-06")
@pytest.mark.parametrize("fraction", [0.3, 0.5, 0.7, 0.9])
def test_clip_cut_at_any_point_fails_instead_of_reporting_partial_results(
    analytics, store, fraction
):
    whole = (CLIPS_DIR / "single_box__mjpeg.avi").read_bytes()
    cut = whole[: int(len(whole) * fraction)]
    response = upload(analytics, "single_box__mjpeg.avi", content=cut, sensitivity="high")
    assert response.status_code == 202, response.text
    job_id = response.json()["job_id"]

    job = wait_for_job(analytics, job_id)

    assert job["status"] == "failed", job
    assert job["failure_code"] == "DECODE_ERROR"
    assert stored_events(store, job_id) == []


@pytest.mark.req("REQ-ERR-06")
def test_job_status_json_for_a_failed_job_carries_the_failure_code(analytics):
    name = "truncated.avi"
    job_id = upload(analytics, name, content=(BAD / name).read_bytes()).json()["job_id"]
    wait_for_job(analytics, job_id)
    body = json.loads(analytics.get(f"/v1/jobs/{job_id}").text)
    assert (body["status"], body["failure_code"]) == ("failed", "DECODE_ERROR")
