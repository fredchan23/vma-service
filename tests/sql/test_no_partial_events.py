"""A failed job never leaves events behind (REQ-STORE-04, REQ-ERR-06), checked in the database."""

import pytest
from helpers import REPO_ROOT, upload, wait_for_job

BAD = REPO_ROOT / "tests" / "data" / "bad"


@pytest.fixture(scope="module")
def failed_job_ids(analytics) -> list[str]:
    """Run a few jobs that must fail and return their ids."""
    ids = []
    for name in ("truncated.avi", "truncated.mp4"):
        for sensitivity in ("medium", "high"):
            response = upload(
                analytics, name, content=(BAD / name).read_bytes(), sensitivity=sensitivity
            )
            assert response.status_code == 202, response.text
            job = wait_for_job(analytics, response.json()["job_id"])
            assert job["status"] == "failed"
            ids.append(response.json()["job_id"])
    return ids


@pytest.mark.req("REQ-STORE-04")
def test_failed_jobs_have_no_event_rows(db, failed_job_ids):
    count = db.execute(
        "SELECT count(*) FROM store.events WHERE job_id = ANY(%s)", (failed_job_ids,)
    ).fetchone()[0]
    assert count == 0


@pytest.mark.req("REQ-STORE-04")
def test_no_failed_job_anywhere_has_events(db, failed_job_ids):
    """Global invariant over every job the service created, not only the ones made here.

    Rows with the filename seed.avi are inserted directly by other tests to exercise the events
    endpoint (a failed job that has events on purpose), so they are not service output.
    """
    orphans = db.execute(
        "SELECT j.id, j.failure_code, count(*) FROM store.events e "
        "JOIN analytics.jobs j ON j.id = e.job_id "
        "WHERE j.status = 'failed' AND j.filename <> 'seed.avi' "
        "GROUP BY j.id, j.failure_code"
    ).fetchall()
    assert orphans == []


@pytest.mark.req("REQ-ERR-06")
def test_failed_rows_record_the_code_and_a_finish_time(db, failed_job_ids):
    rows = db.execute(
        "SELECT status, failure_code, finished_at IS NOT NULL FROM analytics.jobs "
        "WHERE id = ANY(%s)",
        (failed_job_ids,),
    ).fetchall()
    assert rows and all(row == ("failed", "DECODE_ERROR", True) for row in rows)


@pytest.mark.req("REQ-API-02")
def test_failure_code_is_only_set_on_failed_jobs(db, failed_job_ids):
    wrong = db.execute(
        "SELECT count(*) FROM analytics.jobs "
        "WHERE filename <> 'seed.avi' AND (status = 'failed') <> (failure_code IS NOT NULL)"
    ).fetchone()[0]
    assert wrong == 0
