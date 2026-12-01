"""Event store killed while a job is running (REQ-ERR-07), end to end on the fault stack.

The job is slow (60 frames at the fault stack's delay), so the store is killed with the job part
way through. The job still finishes reading the clip, then its single post to the store fails,
the client retries 1 + 2 + 4 s, and the job ends `failed` / `STORE_UNAVAILABLE`: not hung.
"""

import time

import httpx
import pytest
from helpers import job_log_messages, kill_service, upload, wait_for_job, wait_until_part_way

CLIP = "gap_greater_than_4__h264-lossless.mp4"  # two events, so a post is always attempted
BACKOFF_S = [1.0, 2.0, 4.0]  # default schedule (REQ-ERR-07)
ATTEMPTS = len(BACKOFF_S) + 1
STORE_TIMEOUT_S = (
    5  # per attempt; a dead container costs about 4 s of it (DNS failure), see RCA-001
)
CLIP_REMAINDER_S = 6  # at most: 60 frames at the fault stack's 100 ms


@pytest.fixture
def job_running_then_store_killed(analytics, stack_intact):
    """Start a job, wait until it is part way, kill the event store; yields (job_id, killed_at)."""
    job_id = upload(analytics, CLIP, "medium").json()["job_id"]
    wait_until_part_way(analytics, job_id)
    kill_service("event-store")
    killed_at = time.monotonic()
    # Guard: if the job were already over, this would test nothing.
    assert analytics.get(f"/v1/jobs/{job_id}").json()["status"] == "processing"
    return job_id, killed_at


@pytest.mark.req("REQ-ERR-07")
def test_job_ends_failed_with_store_unavailable_not_hung(analytics, job_running_then_store_killed):
    job_id, killed_at = job_running_then_store_killed

    job = wait_for_job(analytics, job_id, timeout_s=60)
    elapsed = time.monotonic() - killed_at

    assert (job["status"], job["failure_code"]) == ("failed", "STORE_UNAVAILABLE")
    # Bounded: the rest of the clip, the backoff sleeps, and at most STORE_TIMEOUT_S per attempt.
    budget = CLIP_REMAINDER_S + sum(BACKOFF_S) + ATTEMPTS * STORE_TIMEOUT_S + 5
    assert elapsed < budget, f"took {elapsed:.1f} s after the kill, budget {budget:.0f} s"


@pytest.mark.req("REQ-ERR-07")
def test_the_retries_are_attempted_and_logged(analytics, job_running_then_store_killed):
    job_id, _ = job_running_then_store_killed
    wait_for_job(analytics, job_id, timeout_s=60)

    attempts = [m for m in job_log_messages("analytics", job_id) if "store post failed" in m]
    assert len(attempts) == ATTEMPTS, attempts  # the first attempt plus three retries
    assert [m.split("retrying in ")[1] for m in attempts[:-1]] == [f"{b:.2f}s" for b in BACKOFF_S]
    assert attempts[-1].endswith("giving up")


@pytest.mark.req("REQ-ERR-07")
def test_no_events_are_stored_for_the_failed_job(analytics, db, job_running_then_store_killed):
    job_id, _ = job_running_then_store_killed
    wait_for_job(analytics, job_id, timeout_s=60)

    count = db.execute("SELECT count(*) FROM store.events WHERE job_id = %s", (job_id,)).fetchone()
    assert count[0] == 0


@pytest.mark.req("REQ-OPS-01")
def test_analytics_stays_healthy_and_keeps_answering_while_the_store_is_down(
    analytics, analytics_url, job_running_then_store_killed
):
    job_id, _ = job_running_then_store_killed
    wait_for_job(analytics, job_id, timeout_s=60)

    assert httpx.get(f"{analytics_url}/health", timeout=3).status_code == 200
    assert analytics.get(f"/v1/jobs/{job_id}").status_code == 200
    # The status endpoint needs only analytics' own database; the events endpoint needs the store.
    assert analytics.get(f"/v1/jobs/{job_id}/events").status_code == 409  # failed job, no results
