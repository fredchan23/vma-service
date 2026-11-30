"""Job runner: reader, detector and event store wired together (REQ-API-02, REQ-STORE-04,
REQ-OPS-03, REQ-ERR-06). Uses exact-tier (lossless) clips so results are asserted exactly."""

import json
from pathlib import Path

import pytest
from helpers import CLIPS_DIR, compose, upload, wait_for_job

DATA = Path(__file__).resolve().parents[1] / "data"
EXPECTED = json.loads((DATA / "expected.json").read_text(encoding="utf-8"))


def stored_events(store, job_id: str) -> list[dict]:
    response = store.get("/v1/events", params={"job_id": job_id, "limit": 500})
    assert response.status_code == 200
    return response.json()["events"]


def simplified(events: list[dict]) -> list[tuple[int, int, int, int]]:
    return [(e["start_frame"], e["end_frame"], e["start_ms"], e["end_ms"]) for e in events]


def expected(clip_id: str, level: str) -> list[tuple[int, int, int, int]]:
    return [
        (e["start_frame"], e["end_frame"], e["start_ms"], e["end_ms"])
        for e in EXPECTED[clip_id]["events"][level]
    ]


@pytest.mark.req("REQ-API-02")
def test_valid_clip_ends_done_with_media_properties_and_progress_recorded(analytics):
    job_id = upload(analytics, "single_box__h264-lossless.mp4").json()["job_id"]

    job = wait_for_job(analytics, job_id)

    assert job["status"] == "done"
    assert job["failure_code"] is None
    assert (job["width"], job["height"]) == (320, 240)
    assert job["fps"] == pytest.approx(25.0)
    assert job["frames_processed"] == 60


@pytest.mark.req("REQ-DET-07")
def test_fractional_frame_rate_is_stored_as_opencv_reports_it(analytics):
    job_id = upload(analytics, "fps_29_97__h264-lossless.mp4").json()["job_id"]
    job = wait_for_job(analytics, job_id)
    assert job["status"] == "done"
    assert job["fps"] == pytest.approx(30000 / 1001, abs=1e-3)


@pytest.mark.req("REQ-STORE-04")
def test_runner_posts_the_detected_events_to_the_event_store(analytics, store):
    job_id = upload(analytics, "gap_greater_than_4__h264-lossless.mp4").json()["job_id"]
    assert wait_for_job(analytics, job_id)["status"] == "done"
    events = stored_events(store, job_id)
    assert simplified(events) == expected("gap_greater_than_4", "medium")
    assert len({e["event_id"] for e in events}) == len(events)


@pytest.mark.req("REQ-API-02")
def test_clip_without_motion_at_the_chosen_sensitivity_is_done_with_no_events(analytics, store):
    # The small box is only visible to the high preset, so medium finds nothing.
    job_id = upload(analytics, "detected_at_high_only__h264-lossless.mp4", "medium").json()[
        "job_id"
    ]
    assert wait_for_job(analytics, job_id)["status"] == "done"
    assert stored_events(store, job_id) == []


@pytest.mark.req("REQ-API-02")
def test_sensitivity_changes_what_is_detected(analytics, store):
    job_id = upload(analytics, "detected_at_high_only__h264-lossless.mp4", "high").json()["job_id"]
    assert wait_for_job(analytics, job_id)["status"] == "done"
    assert simplified(stored_events(store, job_id)) == expected("detected_at_high_only", "high")


@pytest.mark.req("REQ-ERR-06")
def test_truncated_clip_fails_with_decode_error_and_stores_no_events(analytics, store, db):
    whole = (CLIPS_DIR / "single_box__mjpeg.avi").read_bytes()
    job_id = upload(analytics, "single_box__mjpeg.avi", content=whole[: len(whole) // 2]).json()[
        "job_id"
    ]

    job = wait_for_job(analytics, job_id)

    assert job["status"] == "failed"
    assert job["failure_code"] == "DECODE_ERROR"
    assert stored_events(store, job_id) == []
    assert (
        db.execute("SELECT count(*) FROM store.events WHERE job_id = %s", (job_id,)).fetchone()[0]
        == 0
    )


@pytest.mark.req("REQ-OPS-03")
def test_every_runner_log_line_carries_the_job_id(analytics):
    job_id = upload(analytics, "single_box__h264-lossless.mp4").json()["job_id"]
    wait_for_job(analytics, job_id)

    lines = [
        json.loads(line)
        for line in compose("logs", "--no-log-prefix", "analytics").stdout.splitlines()
        if line.startswith("{")
    ]
    runner_lines = [line for line in lines if line["logger"] == "analytics-service.runner"]
    mine = [line for line in runner_lines if line.get("job_id") == job_id]
    assert mine, "no runner log lines for this job"
    assert all("job_id" in line for line in runner_lines), "a runner log line has no job_id"


@pytest.mark.req("REQ-API-02")
def test_upload_temp_file_is_removed_after_the_job_finishes(analytics):
    job_id = upload(analytics, "single_box__h264-lossless.mp4").json()["job_id"]
    wait_for_job(analytics, job_id)
    leftover = compose("exec", "-T", "analytics", "ls", "/tmp/vma-uploads").stdout
    assert job_id not in leftover
