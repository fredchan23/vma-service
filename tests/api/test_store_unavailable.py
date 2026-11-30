"""Event store unreachable (REQ-ERR-07), end to end with the real container stopped.

Marked `fault` because it stops containers; it runs in the fault job, not the fast suite. The
analytics container is recreated with a tiny backoff so the test does not wait 1 + 2 + 4 s, and
restored to its defaults afterwards.
"""

import json

import pytest
from helpers import compose, expected_events, upload, wait_for_job, wait_until

pytestmark = pytest.mark.fault

CLIP = "gap_greater_than_4__h264-lossless.mp4"  # two events, so a post is always attempted


def recreate_analytics(env: dict[str, str] | None = None) -> None:
    """Recreate only the analytics container (no dependencies) and wait for it to be healthy."""
    compose("up", "-d", "--no-deps", "--force-recreate", "--wait", "analytics", env=env)


def runner_log_lines(job_id: str) -> list[dict]:
    out = compose("logs", "--no-log-prefix", "analytics").stdout
    lines = [json.loads(line) for line in out.splitlines() if line.startswith("{")]
    return [line for line in lines if line.get("job_id") == job_id]


@pytest.fixture
def store_down():
    """Stop the event store for the test; always bring it, and default analytics, back."""
    compose("stop", "event-store")
    try:
        yield
    finally:
        compose("start", "event-store")
        compose("up", "-d", "--wait", "event-store")
        recreate_analytics()


@pytest.mark.req("REQ-ERR-07")
def test_job_fails_with_store_unavailable_after_the_retries_are_used_up(analytics, store_down):
    recreate_analytics({"STORE_RETRIES": "2", "STORE_BACKOFF_BASE_S": "0.05"})
    job_id = upload(analytics, CLIP, "medium").json()["job_id"]

    job = wait_for_job(analytics, job_id, timeout_s=30)

    assert job["status"] == "failed"
    assert job["failure_code"] == "STORE_UNAVAILABLE"
    attempts = [r for r in runner_log_lines(job_id) if "attempt" in r.get("message", "")]
    assert len(attempts) >= 3, "expected the first attempt plus two retries to be logged"


@pytest.mark.req("REQ-ERR-07")
def test_a_failed_post_leaves_no_events_and_the_service_recovers(analytics, db, store_down):
    recreate_analytics({"STORE_RETRIES": "1", "STORE_BACKOFF_BASE_S": "0.05"})
    job_id = upload(analytics, CLIP, "medium").json()["job_id"]
    assert wait_for_job(analytics, job_id, timeout_s=30)["failure_code"] == "STORE_UNAVAILABLE"

    compose("start", "event-store")
    compose("up", "-d", "--wait", "event-store")
    recreate_analytics()

    count = db.execute("SELECT count(*) FROM store.events WHERE job_id = %s", (job_id,)).fetchone()
    assert count[0] == 0
    healthy_job = upload(analytics, CLIP, "medium").json()["job_id"]
    assert wait_for_job(analytics, healthy_job)["status"] == "done"


@pytest.mark.req("REQ-ERR-07")
def test_retry_succeeds_when_the_store_comes_back_and_events_are_stored_once(
    analytics, db, store_down
):
    # Long enough window (0.5 + 1 + 2 + 4 + 8 + 16 s) to start the store while retrying.
    recreate_analytics({"STORE_RETRIES": "6", "STORE_BACKOFF_BASE_S": "0.5"})
    job_id = upload(analytics, CLIP, "medium").json()["job_id"]

    # Wait until the first attempt has failed and been logged, then bring the store back.
    wait_until(
        lambda: any("attempt" in r.get("message", "") for r in runner_log_lines(job_id)),
        timeout_s=20,
        description="the first failed post attempt to be logged",
    )
    compose("start", "event-store")

    job = wait_for_job(analytics, job_id, timeout_s=60)

    assert job["status"] == "done", job
    rows = db.execute(
        "SELECT start_frame, end_frame FROM store.events WHERE job_id = %s ORDER BY start_frame",
        (job_id,),
    ).fetchall()
    want = expected_events(CLIP, "medium")
    assert rows == [(e["start_frame"], e["end_frame"]) for e in want]
