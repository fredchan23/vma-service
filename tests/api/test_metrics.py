"""GET /metrics returns Prometheus text and its counters move after a job (REQ-OPS-04)."""

import re

import pytest
from helpers import upload, wait_for_job

CLIP = "single_box__h264-lossless.mp4"
FRAMES = 60


def scrape(analytics) -> tuple[str, dict[str, float]]:
    """The /metrics body and its samples as {"name{labels}": value}."""
    response = analytics.get("/metrics")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    samples = {}
    for line in response.text.splitlines():
        if line and not line.startswith("#"):
            name, value = line.rsplit(" ", 1)
            samples[name] = float(value)
    return response.text, samples


def sample(samples: dict[str, float], name: str) -> float:
    return samples.get(name, 0.0)


@pytest.mark.req("REQ-OPS-04")
def test_metrics_is_prometheus_text_with_the_expected_series(analytics):
    text, _ = scrape(analytics)

    for series, kind in [
        ("vma_http_requests_total", "counter"),
        ("vma_http_request_duration_seconds", "histogram"),
        ("vma_jobs_total", "counter"),
        ("vma_frames_processed_total", "counter"),
    ]:
        assert f"# TYPE {series} {kind}" in text


@pytest.mark.req("REQ-OPS-04")
def test_counters_move_after_a_job(analytics):
    _, before = scrape(analytics)

    job_id = upload(analytics, CLIP, "medium").json()["job_id"]
    assert wait_for_job(analytics, job_id)["status"] == "done"
    _, after = scrape(analytics)

    def grew(name: str, by: float) -> None:
        assert sample(after, name) - sample(before, name) >= by, name

    grew('vma_jobs_total{status="queued"}', 1)
    grew('vma_jobs_total{status="done"}', 1)
    grew("vma_frames_processed_total", FRAMES)
    grew('vma_http_requests_total{method="POST",path="/v1/jobs",status="202"}', 1)
    grew('vma_http_requests_total{method="GET",path="/v1/jobs/{job_id}",status="200"}', 1)
    grew('vma_http_request_duration_seconds_count{method="POST",path="/v1/jobs"}', 1)


@pytest.mark.req("REQ-OPS-04")
def test_histogram_buckets_are_cumulative_and_end_at_the_count(analytics):
    analytics.get("/health")
    _, samples = scrape(analytics)
    prefix = 'vma_http_request_duration_seconds_bucket{method="GET",path="/health",le='

    counts = [v for k, v in samples.items() if k.startswith(prefix)]
    total = samples['vma_http_request_duration_seconds_count{method="GET",path="/health"}']

    assert counts == sorted(counts), "bucket counts must not decrease as `le` grows"
    assert counts[-1] == total  # the +Inf bucket holds every observation


@pytest.mark.req("REQ-OPS-04")
def test_unknown_paths_share_one_label_so_probes_cannot_grow_the_output(analytics):
    for i in range(5):
        analytics.get(f"/no-such-path-{i}")
    text, _ = scrape(analytics)

    assert not re.search(r'path="/no-such-path', text)
    assert 'path="unmatched"' in text
