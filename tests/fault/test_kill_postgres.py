"""Postgres killed while a job is running (REQ-ERR-09), end to end on the fault stack.

Specified: both /health endpoints answer 503; status writes retry with backoff and then log
`STATUS_WRITE_FAILED`; the job may stay `processing` until the next restart, when the startup
sweep marks it `INTERRUPTED`; the services recover once Postgres is back.

Observed (see docs/rca/RCA-001.md): health, recovery, the stuck job and the sweep all match. The
status-write retry and the `STATUS_WRITE_FAILED` log do not exist, so that one test is an expected
failure (strict: it starts failing the day the SUT is fixed, which is the cue to remove the mark).
"""

import httpx
import pytest
from helpers import (
    compose,
    job_log_messages,
    kill_service,
    upload,
    wait_until,
    wait_until_part_way,
)

CLIP = "single_box__h264-lossless.mp4"
HEALTH_TIMEOUT_S = 60


def health(url: str) -> int | None:
    try:
        return httpx.get(f"{url}/health", timeout=4).status_code
    except httpx.TransportError:
        return None


def wait_for_health(url: str, status: int, description: str) -> None:
    wait_until(
        lambda: health(url) == status,
        timeout_s=HEALTH_TIMEOUT_S,
        interval_s=0.5,
        description=description,
    )


@pytest.fixture
def postgres_killed_mid_job(analytics, stack_intact):
    """Start a job, kill Postgres once it is part way; yields the job id."""
    job_id = upload(analytics, CLIP, "medium").json()["job_id"]
    wait_until_part_way(analytics, job_id)
    kill_service("postgres")
    return job_id


@pytest.mark.req("REQ-ERR-09")
def test_both_health_endpoints_answer_503_while_postgres_is_down(
    analytics_url, store_url, postgres_killed_mid_job
):
    wait_for_health(analytics_url, 503, "analytics /health to answer 503")
    wait_for_health(store_url, 503, "event store /health to answer 503")
    for url in (analytics_url, store_url):
        body = httpx.get(f"{url}/health", timeout=4).json()
        assert body["error"]["code"] == "DATABASE_UNAVAILABLE"


@pytest.mark.req("REQ-ERR-09")
def test_services_recover_when_postgres_returns(analytics_url, store_url, postgres_killed_mid_job):
    wait_for_health(analytics_url, 503, "analytics /health to answer 503")

    compose("start", "postgres")

    wait_for_health(analytics_url, 200, "analytics /health to recover")
    wait_for_health(store_url, 200, "event store /health to recover")


@pytest.mark.req("REQ-ERR-09")
def test_the_job_is_left_processing_then_interrupted_by_the_next_restart(
    analytics, analytics_url, db, postgres_killed_mid_job
):
    job_id = postgres_killed_mid_job
    # The first failed status write ends the job's thread; wait for that before Postgres returns.
    wait_until(
        lambda: any("job crashed" in m for m in job_log_messages("analytics", job_id)),
        timeout_s=30,
        description="the job to hit the database outage",
    )
    compose("start", "postgres")
    wait_for_health(analytics_url, 200, "analytics /health to recover")

    # Specified outcome: the job may remain processing, and it does, with no progress.
    first = analytics.get(f"/v1/jobs/{job_id}").json()
    assert first["status"] == "processing"
    # Nothing moves it: for 3 s the job neither advances nor finishes.
    with pytest.raises(AssertionError, match="timed out"):
        wait_until(
            lambda: analytics.get(f"/v1/jobs/{job_id}").json() != first,
            timeout_s=3,
            description="the stuck job to change",
        )
    count = db.execute("SELECT count(*) FROM store.events WHERE job_id = %s", (job_id,)).fetchone()
    assert count[0] == 0

    compose("restart", "analytics")
    wait_for_health(analytics_url, 200, "analytics healthy after the restart")

    swept = analytics.get(f"/v1/jobs/{job_id}").json()
    assert (swept["status"], swept["failure_code"]) == ("failed", "INTERRUPTED")


@pytest.mark.req("REQ-ERR-09")
@pytest.mark.xfail(
    strict=True,
    reason="RCA-001 finding 3: no status-write retry and no STATUS_WRITE_FAILED log in the SUT",
)
def test_status_write_failures_are_logged_as_status_write_failed(postgres_killed_mid_job):
    job_id = postgres_killed_mid_job
    wait_until(
        lambda: any("job crashed" in m for m in job_log_messages("analytics", job_id)),
        timeout_s=30,
        description="the job to hit the database outage",
    )
    codes = [r for r in job_log_messages("analytics", job_id) if "STATUS_WRITE_FAILED" in r]
    assert codes, "no STATUS_WRITE_FAILED log line for the job"
