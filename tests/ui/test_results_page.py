"""The results page in a real browser (REQ-UI-01, REQ-UI-02).

Jobs are made through the public API; the browser only looks at the page. Elements are found by
`data-testid`, so a wording or layout change does not break the tests.
"""

import pytest
from helpers import REPO_ROOT, upload, wait_for_job
from playwright.sync_api import Page, expect

CLIP = "gap_greater_than_4__h264-lossless.mp4"  # two events at medium
TRUNCATED = REPO_ROOT / "tests" / "data" / "bad" / "truncated.avi"


def finished_job(analytics, clip: str, **kw) -> str:
    response = upload(analytics, clip, "medium", **kw)
    assert response.status_code == 202, response.text
    job_id = response.json()["job_id"]
    wait_for_job(analytics, job_id)
    return job_id


@pytest.mark.req("REQ-UI-01")
def test_done_job_renders_its_events(page: Page, analytics, analytics_url):
    job_id = finished_job(analytics, CLIP)
    api_events = analytics.get(f"/v1/jobs/{job_id}/events").json()["events"]
    assert len(api_events) == 2, "precondition: the clip has several events"

    page.goto(f"{analytics_url}/ui/jobs/{job_id}")

    expect(page.get_by_test_id("status")).to_have_text("done")
    expect(page.get_by_test_id("event-count")).to_have_text("2")
    rows = page.get_by_test_id("event-row")
    expect(rows).to_have_count(2)
    for index, event in enumerate(api_events):
        cells = rows.nth(index).locator("td")
        expect(cells.nth(1)).to_have_text(str(event["start_frame"]))
        expect(cells.nth(2)).to_have_text(str(event["end_frame"]))
        expect(cells.nth(3)).to_have_text(str(event["start_ms"]))
        expect(cells.nth(4)).to_have_text(str(event["end_ms"]))
    expect(page.get_by_test_id("error")).to_have_count(0)


@pytest.mark.req("REQ-UI-02")
def test_failed_job_renders_its_failure_code(page: Page, analytics, analytics_url):
    job_id = finished_job(analytics, "truncated.avi", content=TRUNCATED.read_bytes())

    page.goto(f"{analytics_url}/ui/jobs/{job_id}")

    expect(page.get_by_test_id("status")).to_have_text("failed")
    expect(page.get_by_test_id("failure-code")).to_have_text("DECODE_ERROR")
    expect(page.get_by_test_id("events")).to_have_count(0)
