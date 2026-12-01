"""Service restart (REQ-ERR-08): jobs left `queued` or `processing` become failed/INTERRUPTED.

Marked `fault` because it restarts the analytics container. The mid-job test slows the job down
with PER_FRAME_DELAY_MS so there is a window to restart in, then restores the default container.
"""

import uuid

import httpx
import psycopg
import pytest
from helpers import compose, upload, wait_for_job, wait_until

pytestmark = pytest.mark.fault

CLIP = "single_box__h264-lossless.mp4"


def seed(db_url_for, status: str, **columns) -> str:
    """Insert a job row directly, as the analytics role, with a given status."""
    job_id = str(uuid.uuid4())
    failure = columns.get("failure_code", "SEEDED" if status == "failed" else None)
    with psycopg.connect(db_url_for("analytics_rw", "analytics_rw_dev")) as conn:
        conn.execute(
            "INSERT INTO analytics.jobs (id, filename, status, sensitivity, failure_code) "
            "VALUES (%s, 'sweep-seed.avi', %s, 'medium', %s)",
            (job_id, status, failure),
        )
    return job_id


def restart_analytics(analytics_url: str) -> None:
    compose("restart", "analytics")
    wait_until(
        lambda: httpx.get(f"{analytics_url}/health", timeout=2).status_code == 200,
        timeout_s=60,
        description="analytics to be healthy after the restart",
    )


def row(db, job_id: str) -> tuple:
    return db.execute(
        "SELECT status, failure_code, finished_at IS NOT NULL FROM analytics.jobs WHERE id = %s",
        (job_id,),
    ).fetchone()


@pytest.fixture
def default_analytics():
    yield
    compose("up", "-d", "--no-deps", "--force-recreate", "--wait", "analytics")


@pytest.mark.req("REQ-ERR-08")
def test_processing_jobs_are_failed_as_interrupted_on_startup(
    analytics, analytics_url, db, db_url_for
):
    stuck = seed(db_url_for, "processing")
    assert row(db, stuck) == ("processing", None, False)

    restart_analytics(analytics_url)

    assert row(db, stuck) == ("failed", "INTERRUPTED", True)
    body = analytics.get(f"/v1/jobs/{stuck}").json()
    assert (body["status"], body["failure_code"]) == ("failed", "INTERRUPTED")


@pytest.mark.req("REQ-ERR-08")
def test_queued_jobs_are_failed_as_interrupted_on_startup(analytics, analytics_url, db, db_url_for):
    waiting = seed(db_url_for, "queued")
    assert row(db, waiting) == ("queued", None, False)

    restart_analytics(analytics_url)

    assert row(db, waiting) == ("failed", "INTERRUPTED", True)
    body = analytics.get(f"/v1/jobs/{waiting}").json()
    assert (body["status"], body["failure_code"]) == ("failed", "INTERRUPTED")


@pytest.mark.req("REQ-ERR-08")
def test_sweep_leaves_finished_jobs_alone(analytics_url, db, db_url_for):
    done = seed(db_url_for, "done")
    failed = seed(db_url_for, "failed", failure_code="DECODE_ERROR")
    before = {job: row(db, job) for job in (done, failed)}

    restart_analytics(analytics_url)

    assert {job: row(db, job) for job in (done, failed)} == before


@pytest.mark.req("REQ-ERR-08")
def test_sweep_is_idempotent_and_keeps_the_first_finish_time(analytics_url, db, db_url_for):
    stuck = seed(db_url_for, "processing")
    restart_analytics(analytics_url)
    first = db.execute("SELECT finished_at FROM analytics.jobs WHERE id = %s", (stuck,)).fetchone()

    restart_analytics(analytics_url)

    second = db.execute("SELECT finished_at FROM analytics.jobs WHERE id = %s", (stuck,)).fetchone()
    assert row(db, stuck) == ("failed", "INTERRUPTED", True)
    assert first == second


@pytest.mark.req("REQ-ERR-08")
def test_events_of_an_interrupted_job_are_not_exposed(analytics, analytics_url, db_url_for):
    stuck = seed(db_url_for, "processing")
    restart_analytics(analytics_url)
    response = analytics.get(f"/v1/jobs/{stuck}/events")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "JOB_NOT_DONE"


@pytest.mark.req("REQ-ERR-08")
def test_restart_in_the_middle_of_a_real_job_marks_it_interrupted_with_no_events(
    analytics, analytics_url, db, store, default_analytics
):
    # 60 frames at 200 ms each: a 12 s job, so there is time to restart it half way.
    compose(
        "up", "-d", "--no-deps", "--force-recreate", "--wait", "analytics",
        env={"PER_FRAME_DELAY_MS": "200"},
    )  # fmt: skip
    job_id = upload(analytics, CLIP, "medium").json()["job_id"]
    wait_until(
        lambda: (
            analytics.get(f"/v1/jobs/{job_id}").json()["status"] == "processing"
            and analytics.get(f"/v1/jobs/{job_id}").json()["frames_processed"] > 0
        ),
        timeout_s=30,
        description="the job to be part way through",
    )

    restart_analytics(analytics_url)

    job = wait_for_job(analytics, job_id, timeout_s=30)
    assert job["status"] == "failed"
    assert job["failure_code"] == "INTERRUPTED"
    assert job["frames_processed"] < 60
    events = store.get("/v1/events", params={"job_id": job_id}).json()["events"]
    assert events == []
    assert row(db, job_id) == ("failed", "INTERRUPTED", True)


@pytest.mark.req("REQ-ERR-08")
def test_restart_fails_the_running_job_and_the_queued_ones_with_no_events(
    analytics, analytics_url, db, store, default_analytics
):
    # One slot and 200 ms per frame: of three jobs, one is processing and two wait as queued.
    compose(
        "up", "-d", "--no-deps", "--force-recreate", "--wait", "analytics",
        env={"PER_FRAME_DELAY_MS": "200", "MAX_CONCURRENT_JOBS": "1"},
    )  # fmt: skip
    job_ids = [upload(analytics, CLIP, "medium").json()["job_id"] for _ in range(3)]
    wait_until(
        lambda: (
            sorted(analytics.get(f"/v1/jobs/{j}").json()["status"] for j in job_ids)
            == ["processing", "queued", "queued"]
        ),
        timeout_s=30,
        description="one job processing and two queued",
    )

    restart_analytics(analytics_url)

    for job_id in job_ids:
        job = wait_for_job(analytics, job_id, timeout_s=30)
        assert (job["status"], job["failure_code"]) == ("failed", "INTERRUPTED"), job_id
        assert row(db, job_id) == ("failed", "INTERRUPTED", True)
        events = store.get("/v1/events", params={"job_id": job_id}).json()["events"]
        assert events == [], job_id
