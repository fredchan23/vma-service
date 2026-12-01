"""Analytics service killed while a job is running, then started again (REQ-ERR-08).

A SIGKILL gives the service no chance to tidy up, so the job row is left `processing` until the
service starts again and its startup sweep marks it `INTERRUPTED`. Nothing may reach the store.
"""

import httpx
import pytest
from helpers import compose, kill_service, upload, wait_for_job, wait_until, wait_until_part_way

CLIP = "single_box__h264-lossless.mp4"


def status_in_db(db, job_id: str) -> tuple:
    return db.execute(
        "SELECT status, failure_code, finished_at IS NOT NULL FROM analytics.jobs WHERE id = %s",
        (job_id,),
    ).fetchone()


@pytest.fixture
def killed_mid_job(analytics, db, stack_intact):
    job_id = upload(analytics, CLIP, "medium").json()["job_id"]
    wait_until_part_way(analytics, job_id)
    kill_service("analytics")
    return job_id


@pytest.mark.req("REQ-ERR-08")
def test_a_killed_service_leaves_the_job_processing_until_it_starts_again(db, killed_mid_job):
    assert status_in_db(db, killed_mid_job) == ("processing", None, False)


@pytest.mark.req("REQ-ERR-08")
def test_after_the_restart_the_job_is_interrupted_and_nothing_was_stored(
    analytics, analytics_url, db, killed_mid_job
):
    compose("start", "analytics")
    wait_until(
        lambda: httpx.get(f"{analytics_url}/health", timeout=2).status_code == 200,
        timeout_s=60,
        description="analytics healthy after the kill",
    )

    job = wait_for_job(analytics, killed_mid_job, timeout_s=30)

    assert (job["status"], job["failure_code"]) == ("failed", "INTERRUPTED")
    assert 0 < job["frames_processed"] < 60
    assert status_in_db(db, killed_mid_job) == ("failed", "INTERRUPTED", True)
    count = db.execute(
        "SELECT count(*) FROM store.events WHERE job_id = %s", (killed_mid_job,)
    ).fetchone()
    assert count[0] == 0


@pytest.mark.req("REQ-ERR-08")
def test_the_service_accepts_and_finishes_new_work_after_the_restart(
    analytics, analytics_url, killed_mid_job
):
    compose("start", "analytics")
    wait_until(
        lambda: httpx.get(f"{analytics_url}/health", timeout=2).status_code == 200,
        timeout_s=60,
        description="analytics healthy after the kill",
    )

    job_id = upload(analytics, CLIP, "medium").json()["job_id"]

    assert wait_for_job(analytics, job_id, timeout_s=60)["status"] == "done"
