"""Concurrency (spec decision 2): up to MAX_CONCURRENT_JOBS (4) jobs run at once; extras stay
queued until a slot frees. Jobs never mix up their results.

The slow test recreates the analytics container with PER_FRAME_DELAY_MS so jobs last long enough
to observe, then restores the default container.
"""

from concurrent.futures import ThreadPoolExecutor

import pytest
from helpers import assert_events_match, compose, expected_events, upload, wait_for_job, wait_until

CLIPS = [
    "single_box__h264-lossless.mp4",
    "gap_greater_than_4__h264-lossless.mp4",
    "box_at_frame_0__h264-lossless.mp4",
    "stationary_box__h264-lossless.mp4",
    "fps_24__h264-lossless.mp4",
    "gap_exactly_5__h264-lossless.mp4",
    "odd_resolution__h264-lossless.mp4",
    "fps_60__h264-lossless.mp4",
]


def fetch_events(analytics, job_id: str) -> list[dict]:
    return analytics.get(f"/v1/jobs/{job_id}/events", params={"limit": 500}).json()["events"]


@pytest.mark.req("REQ-API-02")
def test_eight_jobs_submitted_at_once_all_finish_with_their_own_results(analytics):
    with ThreadPoolExecutor(max_workers=8) as pool:
        responses = list(pool.map(lambda clip: upload(analytics, clip, "medium"), CLIPS))
    assert [r.status_code for r in responses] == [202] * len(CLIPS)
    job_ids = [r.json()["job_id"] for r in responses]
    assert len(set(job_ids)) == len(CLIPS)

    for clip, job_id in zip(CLIPS, job_ids, strict=True):
        job = wait_for_job(analytics, job_id, timeout_s=90)
        assert job["status"] == "done", (clip, job)
        # each job holds the events of its own clip, not another job's
        assert_events_match(fetch_events(analytics, job_id), expected_events(clip, "medium"), 0)


@pytest.fixture
def slow_analytics():
    """Recreate analytics so each 60-frame job takes about 9 s, and restore it afterwards."""
    compose(
        "up", "-d", "--no-deps", "--force-recreate", "--wait", "analytics",
        env={"PER_FRAME_DELAY_MS": "150", "MAX_CONCURRENT_JOBS": "4"},
    )  # fmt: skip
    yield
    compose("up", "-d", "--no-deps", "--force-recreate", "--wait", "analytics")


@pytest.mark.slow
@pytest.mark.req("REQ-API-02")
def test_four_jobs_run_at_once_and_a_fifth_waits_queued_until_a_slot_frees(
    analytics, db, slow_analytics
):
    clips = CLIPS[:5]
    job_ids = [upload(analytics, clip, "medium").json()["job_id"] for clip in clips]

    def snapshot() -> dict[str, int]:
        """All five statuses in one query: reading them one request at a time can show a job
        that just finished next to one that just started, which never coexisted."""
        rows = db.execute(
            "SELECT status, count(*) FROM analytics.jobs WHERE id = ANY(%s) GROUP BY status",
            (job_ids,),
        ).fetchall()
        return dict(rows)

    wait_until(
        lambda: snapshot().get("processing") == 4,
        timeout_s=20,
        interval_s=0.1,
        description="four jobs to be processing at once",
    )
    first = snapshot()
    assert first.get("processing") == 4
    assert first.get("queued") == 1
    queued = db.execute(
        "SELECT id, frames_processed FROM analytics.jobs WHERE id = ANY(%s) AND status = 'queued'",
        (job_ids,),
    ).fetchall()
    assert [frames for _, frames in queued] == [0]

    # Keep sampling until everything is finished: never more than four at a time, no failures.
    peak = 4
    last: dict[str, int] = {}

    def all_finished() -> bool:
        nonlocal peak, last
        last = snapshot()
        peak = max(peak, last.get("processing", 0))
        return last.get("done", 0) + last.get("failed", 0) == len(job_ids)

    wait_until(all_finished, timeout_s=120, interval_s=0.1, description="all five jobs to finish")
    assert peak == 4
    assert last == {"done": 5}

    for clip, job_id in zip(clips, job_ids, strict=True):
        assert_events_match(fetch_events(analytics, job_id), expected_events(clip, "medium"), 0)
