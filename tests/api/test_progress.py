"""A running job reports how far it has got (REQ-API-02: `frames_processed`).

Written from the spec after the fault matrix showed that nothing watched a job while it ran: a
build that never wrote progress passed every other test. The job is slowed down with
PER_FRAME_DELAY_MS so it can be observed part way, then the default container is restored.
"""

import pytest
from helpers import compose, upload, wait_for_job, wait_until

CLIP = "single_box__h264-lossless.mp4"
FRAMES = 60


@pytest.fixture
def slow_analytics():
    compose(
        "up", "-d", "--no-deps", "--force-recreate", "--wait", "analytics",
        env={"PER_FRAME_DELAY_MS": "100"},
    )  # fmt: skip
    yield
    compose("up", "-d", "--no-deps", "--force-recreate", "--wait", "analytics")


@pytest.mark.req("REQ-API-02")
def test_frames_processed_advances_while_the_job_runs_and_ends_at_the_frame_count(
    analytics, slow_analytics
):
    job_id = upload(analytics, CLIP, "medium").json()["job_id"]
    seen: list[int] = []

    def sample() -> bool:
        body = analytics.get(f"/v1/jobs/{job_id}").json()
        seen.append(body["frames_processed"])
        return body["status"] in ("done", "failed") or len(set(seen)) >= 4

    wait_until(sample, timeout_s=30, interval_s=0.3, description="progress to be observed")

    assert seen == sorted(seen), f"frames_processed went backwards: {seen}"
    assert len(set(seen)) >= 4, f"expected several distinct progress values while running: {seen}"
    assert 0 < max(seen) <= FRAMES
    job = wait_for_job(analytics, job_id, timeout_s=30)
    assert (job["status"], job["frames_processed"]) == ("done", FRAMES)
